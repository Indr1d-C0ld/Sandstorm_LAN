#!/bin/bash
# cpu.sh PID SECONDS -> average %CPU (of one core) and RSS MB over interval
p=$1; t=${2:-20}; hz=$(getconf CLK_TCK)
a=$(awk '{print $14+$15}' /proc/$p/stat); sleep $t; b=$(awk '{print $14+$15}' /proc/$p/stat)
rss=$(awk '/VmRSS/{print int($2/1024)}' /proc/$p/status)
echo "cpu=$(( (b-a)*100/hz/t ))% rss=${rss}MB"
