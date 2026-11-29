"""Test del pannello SandLAN (senza gioco né rete): python3 -m unittest discover -s tests"""
import asyncio
import os
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "server"))

from panel import ini as INI  # noqa: E402
from panel import logtail as LT  # noqa: E402
from panel.ai import AiCatalog  # noqa: E402
from panel.config import Config  # noqa: E402
from panel.core import Controller, PanelError  # noqa: E402
from panel.gamedata import GameData  # noqa: E402
from panel.history import History  # noqa: E402
from panel.library import BUILTIN, Library  # noqa: E402
from panel.rcon import encode, parse_listplayers, parse_property  # noqa: E402


class TestRcon(unittest.TestCase):
    def test_encode(self):
        p = encode(7, 2, "help")
        self.assertEqual(p[:4], (4 + 4 + 4 + 2).to_bytes(4, "little"))
        self.assertTrue(p.endswith(b"help\0\0"))

    def test_listplayers_bots_and_human(self):
        txt = ("ID\t | Name\t\t\t\t | NetID\t\t\t | IP\t\t\t | Score\t\t |\n" + "=" * 79 + "\n"
               "0\t | Osservatore\t | INVALID\t\t | \t\t | 0\t\t | 0\t | Comandante\t | INVALID\t\t | \t\t | 20\t\t | "
               "256\t | Indrid\t | SteamNWI:76561198000000000\t | 192.168.178.40\t | 1340\t\t | ")
        pl = parse_listplayers(txt)
        self.assertEqual([p["name"] for p in pl], ["Osservatore", "Comandante", "Indrid"])
        self.assertTrue(pl[0]["bot"] and pl[1]["bot"])
        self.assertFalse(pl[2]["bot"])
        self.assertEqual(pl[1]["score"], 20)
        self.assertEqual(pl[2]["score"], 1340)

    def test_listplayers_empty(self):
        self.assertEqual(parse_listplayers("ID | Name |\n" + "=" * 79 + "\n"), [])

    def test_property(self):
        self.assertEqual(parse_property('MatchState = "RoundActive"'), "RoundActive")
        self.assertIsNone(parse_property("niente"))


class TestLog(unittest.TestCase):
    def test_tail_backlog(self):
        """Riavvio del pannello con il server acceso: le righe già scritte sono arretrate."""
        async def run():
            with tempfile.TemporaryDirectory() as d:
                p = os.path.join(d, "Insurgency.log")
                with open(p, "w") as f:
                    f.write("vecchia 1\r\nvecchia 2\r\n")
                got, caught = [], []
                t = LT.LogTail(p, lambda line, backlog: got.append((line, backlog)), poll=0.05,
                               on_caught_up=lambda: caught.append(True))
                t.start(fresh=False)
                await asyncio.sleep(0.2)
                with open(p, "a") as f:
                    f.write("nuova\r\n")
                await asyncio.sleep(0.2)
                t.stop()
                return got, caught
        got, caught = asyncio.run(run())
        self.assertEqual(got, [("vecchia 1", True), ("vecchia 2", True), ("nuova", False)])
        self.assertEqual(caught, [True])

    def test_parse_and_classify(self):
        r = LT.parse_line("[2026.11.27-00.35.41:401][411]LogObjectives: Ownership of objective 'OCPushA' changed from 255 to 0")
        self.assertEqual(r["frame"], 411)
        self.assertEqual(r["cat"], "LogObjectives")
        ev = LT.classify(r)
        self.assertEqual(ev["kind"], "objective")
        self.assertEqual(ev["args"], ["OCPushA", "255", "0"])
        st = LT.classify(LT.parse_line("[2026.11.27-00.01.00:841][  5]LogGameState: Match State Changed from LoadingAssets to WaitingToStart"))
        self.assertEqual(st["args"], ["LoadingAssets", "WaitingToStart"])
        rc = LT.classify(LT.parse_line("[2026.11.27-01.00.10:065][300]LogRcon: 127.0.0.1:60236 << listplayers"))
        self.assertEqual(rc["kind"], "rcon")
        self.assertIsNone(LT.parse_line("LogInit: Command Line: x"))

    def test_tail_rotation(self):
        async def run():
            with tempfile.TemporaryDirectory() as d:
                p = os.path.join(d, "Insurgency.log")
                got = []
                t = LT.LogTail(p, lambda line, backlog: got.append(line), poll=0.05)
                t.start(fresh=False)
                with open(p, "w") as f:
                    f.write("uno\r\ndue\r\n")
                await asyncio.sleep(0.2)
                os.replace(p, p + ".old")                 # il server ricomincia il log
                with open(p, "w") as f:
                    f.write("tre\r\nquat")
                await asyncio.sleep(0.2)
                with open(p, "a") as f:
                    f.write("tro\r\n")
                await asyncio.sleep(0.2)
                t.stop()
                return got
        self.assertEqual(asyncio.run(run()), ["uno", "due", "tre", "quattro"])


class TestGameData(unittest.TestCase):
    gd = GameData()

    def test_catalog(self):
        self.assertEqual(len(self.gd.maps), 13)
        self.assertIn("Scenario_Hideout_Checkpoint_Insurgents", self.gd.scenarios)
        self.assertNotIn("Scenario_Farmhouse_Range", self.gd.scenarios)
        self.assertEqual(self.gd.mode_class("Scenario_Hideout_Checkpoint_Insurgents", True), "INSCheckpointHardcoreGameMode")
        self.assertEqual(self.gd.mode_class("Scenario_Hideout_Push_Insurgents", True), "INSPushGameMode")
        self.assertEqual(self.gd.scenarios["Scenario_Hideout_Checkpoint_Insurgents"]["title"], "Hideout · Checkpoint · insorgenti")

    def test_check_value(self):
        self.assertEqual(self.gd.check_value("coop", "SoloEnemies", "30.0"), "30")
        self.assertEqual(self.gd.check_value("coop", "AIDifficulty", "0.55"), "0.55")
        self.assertEqual(self.gd.check_value("*", "bAllowFriendlyFire", "sì"), "True")
        with self.assertRaises(ValueError):
            self.gd.check_value("coop", "SoloEnemies", "tanti")
        with self.assertRaises(ValueError):
            self.gd.check_value("coop", "Inesistente", "1")
        with self.assertRaises(ValueError):
            self.gd.check_value("versus", "SoloEnemies", "3")     # solo nelle cooperative

    def test_effective_specific_wins(self):
        ov = {"*": {"BotAmbushRatio": "0.1"}, "coop": {"BotAmbushRatio": "0.2", "SoloEnemies": "9"},
              "INSCheckpointGameMode": {"BotAmbushRatio": "0.3"}}
        e = self.gd.effective_overrides(ov, "INSCheckpointGameMode")
        self.assertEqual(e["BotAmbushRatio"], "0.3")
        self.assertEqual(e["SoloEnemies"], "9")
        self.assertEqual(self.gd.effective_overrides(ov, "INSOutpostGameMode")["BotAmbushRatio"], "0.2")
        self.assertNotIn("SoloEnemies", self.gd.effective_overrides(ov, "INSPushGameMode"))

    def test_scopes(self):
        names = {p["name"] for p in self.gd.scope_props("coop")}
        self.assertIn("FriendlyBotQuota", names)
        self.assertGreaterEqual(len(self.gd.scope_props("*")), 90)


class TestAi(unittest.TestCase):
    def test_validate(self):
        ai = AiCatalog()
        ok = ai.validate({"/Script/AIModule.AISense_Sight": {"MaxTracesPerTick": "12.0"}, "Sconosciuta": {"x": 1}})
        self.assertEqual(ok, {"/Script/AIModule.AISense_Sight": {"MaxTracesPerTick": "12"}})
        with self.assertRaises(ValueError):
            ai.validate({"/Script/AIModule.AISenseConfig_Sight": {"PeripheralVisionAngleDegrees": "500"}})

    def test_preset_keeps_other_overrides(self):
        ai = AiCatalog()
        s = {"overrides": {"coop": {"SoloEnemies": "30", "AIDifficulty": "0.9"}}, "ai": {}}
        out = ai.apply_preset(s, "reclute")
        self.assertEqual(out["overrides"]["coop"]["SoloEnemies"], "30")
        self.assertEqual(out["overrides"]["coop"]["AIDifficulty"], "0.3")
        self.assertEqual(out["ai_preset"], "reclute")
        orig = ai.apply_preset(s, "originale")
        self.assertNotIn("AIDifficulty", orig["overrides"]["coop"])


class TestController(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = Config(os.path.join(self.tmp.name, "config.json"))
        self.cfg.data["data_dir"] = os.path.join(self.tmp.name, "data")
        self.cfg.data["game"]["root"] = os.path.join(self.tmp.name, "game")
        self.ctl = Controller(self.cfg)

    def tearDown(self):
        self.tmp.cleanup()

    def test_url_and_argv(self):
        s = self.ctl.validate_session({"lighting": "Night", "mutators": ["Hardcore", "Fasullo"], "game_password": "abc"})
        url = self.ctl.build_url(s)
        self.assertTrue(url.startswith("Town?Scenario=Scenario_Hideout_Checkpoint_Insurgents?"))
        self.assertIn("?Lighting=Night", url)
        self.assertIn("?Password=abc", url)
        self.assertIn("?Mutators=Hardcore", url)
        self.assertNotIn("Fasullo", url)
        self.assertIn("SoloEnemies=24", self.ctl.build_url(s, with_overrides=True))
        a = self.ctl.argv(url)
        self.assertIn("-RconListenAddress=127.0.0.1", a)
        self.assertIn("-NoEAC", a)
        self.assertEqual(a[:3], ["nice", "-n", "5"])

    def test_hardcore_only_checkpoint(self):
        s = self.ctl.validate_session({"scenario": "Scenario_Farmhouse_Push_Insurgents", "hardcore": True})
        self.assertFalse(s["hardcore"])
        s = self.ctl.validate_session({"hardcore": True})
        self.assertIn("Game=CheckpointHardcore", self.ctl.build_url(s))

    def test_bot_limit(self):
        with self.assertRaises(PanelError):
            self.ctl.validate_session({"overrides": {"coop": {"SoloEnemies": "100"}}})
        s = self.ctl.validate_session({"scenario": "Scenario_Farmhouse_Push_Insurgents"})
        self.assertEqual(self.ctl.estimate_bots(s), 32)

    def test_bad_inputs(self):
        for patch in ({"scenario": "Scenario_Nope"}, {"game_password": "con spazio"}, {"extra_url": "?a=1 b"},
                      {"overrides": {"coop": {"SoloEnemies": "x"}}}):
            with self.assertRaises(PanelError):
                self.ctl.validate_session(patch)

    def test_files(self):
        s = self.ctl.validate_session({"rotation_enabled": True, "rotation": [
            {"scenario": "Scenario_Tell_Checkpoint_Insurgents", "lighting": "Night"}, "Scenario_Bab_Push_Insurgents"]})
        game = self.ctl.write_files(s)
        self.assertIn("[/Script/Insurgency.INSCheckpointGameMode]", game)
        self.assertIn("SwitchTeamsEveryRound=0", game)
        cyc = open(os.path.join(self.cfg.game_root, "Insurgency", "Config", "Server", "MapCycleSandLAN.txt")).read()
        self.assertEqual(cyc.count("Scenario="), 3)
        self.assertIn('Lighting="Night"', cyc)

    def test_library(self):
        lib = Library(self.cfg.data_dir)
        for b in BUILTIN:
            s = self.ctl.validate_session(Library.to_session(self.ctl.session, b, self.ctl.ai))
            self.assertLessEqual(self.ctl.estimate_bots(s), self.cfg["limits"]["bots_max"], b["id"])
        saved = lib.save({"name": "Prova notturna", "scenario": "Scenario_Tell_Checkpoint_Insurgents"})
        self.assertTrue(saved["id"].startswith("prova-notturna-"))
        self.assertEqual(len(Library(self.cfg.data_dir).user), 1)
        with self.assertRaises(ValueError):
            lib.delete(BUILTIN[0]["id"])
        lib.delete(saved["id"])
        self.assertEqual(lib.user, [])

    def test_render_ini(self):
        txt = INI.render({"A": {"x": 1, "y": ["p", "q"]}, "Vuota": {}})
        self.assertIn("[A]\nx=1\n+y=p\n+y=q\n", txt)
        self.assertNotIn("Vuota", txt)


class TestHistory(unittest.TestCase):
    def test_stats(self):
        with tempfile.TemporaryDirectory() as d:
            h = History(os.path.join(d, "h.db"))
            now = time.time()
            for res, light in (("win", "Night"), ("loss", "Day"), ("win", "Day")):
                h.add_match({"started": now - 600, "ended": now, "scenario": "Scenario_Tell_Checkpoint_Insurgents",
                             "level": "Tell", "mode": "INSCheckpointGameMode", "lighting": light, "result": res,
                             "kills": {"human_kills": 5, "human_deaths": 2, "weapons": {"BP_AKM_C": 5}}})
            st = h.stats()
            self.assertEqual(st["totals"]["matches"], 3)
            self.assertEqual(st["totals"]["wins"], 2)
            self.assertEqual(st["totals"]["kills"], 15)
            self.assertEqual(st["weapons"][0], {"weapon": "BP_AKM_C", "kills": 15})
            self.assertEqual(len(h.matches()), 3)
            self.assertEqual(h.match(1)["scenario"], "Scenario_Tell_Checkpoint_Insurgents")


if __name__ == "__main__":
    unittest.main()


GAME = os.path.join(os.path.dirname(__file__), "..", "sandstorm_server")
HAS_GAME = os.path.isdir(os.path.join(GAME, "Insurgency", "Content", "Paks"))


class TestUe4(unittest.TestCase):
    def test_name_hashes(self):
        from panel.ue4pkg import name_hashes
        self.assertEqual(name_hashes("/Script/Insurgency"), (30881, 30882))
        self.assertEqual(name_hashes("AttackDelayDistant"), (49938, 13611))

    def test_pak_roundtrip(self):
        from panel import ue4pkg as U
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "x_P.pak")
            U.pak_write(p, {"Insurgency/a.uasset": b"abc", "Insurgency/b.uexp": b"\0" * 5000})
            mount, idx = U.pak_index(p)
            self.assertEqual(mount, "../../../")
            self.assertEqual(U.pak_read(p, "Insurgency/b.uexp"), b"\0" * 5000)

    @unittest.skipUnless(HAS_GAME, "file del gioco assenti")
    def test_botskill_package(self):
        from panel import ue4pkg as U
        from panel.botskill import ASSETS, BotSkill
        bs = BotSkill(GAME)
        a, e = bs.original("default")
        pkg = U.Package(a, e)
        self.assertEqual(pkg.build(), (a, e))                      # riscrittura identica
        v = bs.validate(bs.preset("realistico"))
        files = bs.build_files(v)
        self.assertEqual(len(files), 2)                              # Hardcore escluso per default
        p2 = U.Package(files[ASSETS["default"] + ".uasset"], files[ASSETS["default"] + ".uexp"])
        self.assertAlmostEqual(p2.find("MoraleToRetreat").value, 25)
        self.assertAlmostEqual(p2.find("DefaultCategoryConfig.ProjectileSpreadZeroTimeFar").value, 5 * 1.15, places=4)
        self.assertEqual(bs.game_values("hardcore")["AccuracyMultiplier"], 1.25)
        with tempfile.TemporaryDirectory() as d:
            bs2 = BotSkill(d)                                       # pak scritto in una cartella temporanea
            bs2._orig = bs._orig
            os.makedirs(bs2.paks_dir)
            self.assertTrue(bs2.write_pak(v))
            self.assertTrue(os.path.exists(bs2.pak_path))
            self.assertEqual(bs2.write_pak(bs2.validate({})), "")
            self.assertFalse(os.path.exists(bs2.pak_path))


class TestKills(unittest.TestCase):
    def test_actor_and_weapon(self):
        from panel.core import parse_actor, weapon_name
        a = parse_actor("Fuciliere[INVALID, team 1]")
        self.assertEqual((a["name"], a["team"], a["human"]), ("Fuciliere", "1", False))
        h = parse_actor("Indrid Cold[SteamNWI:76561198000000000, team 1]")
        self.assertEqual((h["name"], h["human"]), ("Indrid Cold", True))
        self.assertEqual(weapon_name("BP_Firearm_AKM_C_2147478528"), "AKM")
        self.assertEqual(weapon_name("BP_Projectile_RocketRPG7_C_2147463474"), "RocketRPG7")

    def test_kill_line(self):
        r = LT.parse_line("[2026.11.27-02.39.15:154][945]LogGameplayEvents: Display: Fuciliere[INVALID, team 1] + "
                          "Osservatore[INVALID, team 1] killed Supervisore[INVALID, team 0] with BP_Projectile_F1_C_21")
        ev = LT.classify(r)
        self.assertEqual(ev["kind"], "kill")
        self.assertEqual(ev["args"][1], "Supervisore[INVALID, team 0]")


class TestBalance(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        cfg = Config(os.path.join(self.tmp.name, "config.json"))
        cfg.data["data_dir"] = os.path.join(self.tmp.name, "data")
        cfg.data["game"]["root"] = os.path.join(self.tmp.name, "game")
        self.ctl = Controller(cfg)

    def tearDown(self):
        self.tmp.cleanup()

    def test_friends_follow_enemies(self):
        s = self.ctl.validate_session({"overrides": {"coop": {"SoloEnemies": "30", "FriendlyBotQuota": "5",
                                                              "MinimumEnemies": "20", "MaximumEnemies": "40"}}})
        cls = "INSCheckpointGameMode"
        self.assertEqual(self.ctl.class_values(s, cls)["FriendlyBotQuota"], "29")   # SoloEnemies - 1
        self.assertEqual(self.ctl.class_values(s, cls)["bBots"], "True")
        self.assertEqual(self.ctl.estimate_bots(s), 59)
        # con 4 giocatori: nemici tra 20 e 40 (scala su 8), compagni = nemici - 4
        self.assertEqual(self.ctl.class_values(s, cls, humans=4)["FriendlyBotQuota"], str(round(20 + 20 * 3 / 7) - 4))
        self.assertIn("bBots=True", self.ctl.build_url(s, with_overrides=True))
        s2 = self.ctl.validate_session({"balance_team": False, "overrides": s["overrides"]})
        self.assertEqual(self.ctl.class_values(s2, cls)["FriendlyBotQuota"], "5")
        self.assertEqual(self.ctl.class_values(s2, cls)["bBots"], "True")     # compagni > 0 -> bBots

    def test_respawn_defaults(self):
        s = self.ctl.validate_session({})
        v = self.ctl.class_values(s, "INSCheckpointGameMode")
        self.assertEqual((v["RespawnDelay"], v["bCounterAttackReinforce"], v["bLoseWhenAllPlayersDead"]),
                         ("10", "True", "False"))
        self.assertEqual((v["SoloWaves"], v["SoloReinforcementTime"]), ("100", "8"))
        self.assertNotIn("RespawnDelay", self.ctl.class_values(s, "INSPushGameMode"))

    def test_classes_unlocked(self):
        s = self.ctl.validate_session({})
        for cls in ("INSCheckpointGameMode", "INSPushGameMode", "INSOutpostGameMode"):
            self.assertEqual(self.ctl.class_values(s, cls)["bRestrictClassByPlayerLevel"], "False")

    def test_min_players_only_versus(self):
        s = self.ctl.validate_session({"overrides": {"*": {"MinimumPlayers": "0"}}})
        self.assertNotIn("MinimumPlayers", s["overrides"].get("*", {}))
        self.assertEqual(self.ctl.class_values(s, "INSPushGameMode")["MinimumPlayers"], "0")
        self.assertNotIn("MinimumPlayers", self.ctl.class_values(s, "INSCheckpointGameMode"))
