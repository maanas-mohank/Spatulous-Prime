#!/usr/bin/env bash
# Start the robot on the Pi:  ~/Spatulous-Prime/start.sh
# - stops any old copy first (including one paused with Ctrl+Z), which
#   otherwise holds the GPIO pins and causes "GPIO busy"
# - prints the website address
# Stop the robot with Ctrl+C.

cd "$(dirname "$0")" || exit 1

# Only match commands that *start* with python (".venv/bin/python -m robot.main"),
# not a shell or ssh session whose command line merely mentions it.
OLD='^[^ ]*python[0-9.]* -m robot\.main'
if pgrep -f "$OLD" >/dev/null; then
    echo "Stopping an old copy of the robot program..."
    pkill -9 -f "$OLD"
    sleep 1
fi

PORT="${ROBOT_PORT:-8000}"
echo "Robot website (open on a phone or laptop on the same Wi-Fi):"
echo "  http://$(hostname).local:$PORT"
for ip in $(hostname -I); do
    case "$ip" in
        *:*) ;;                       # skip IPv6
        *) echo "  http://$ip:$PORT" ;;
    esac
done
echo "Press Ctrl+C to stop the robot."
echo

exec .venv/bin/python -m robot.main
