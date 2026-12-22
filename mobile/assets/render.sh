#!/bin/sh
# The app's and the web app's icons from their SVG sources (needs rsvg-convert, librsvg); the PNGs
# are committed, the builds do not render them.
set -eu
cd "$(dirname "$0")"
rsvg-convert -w 1024 -h 1024 icon.svg -o icon.png
rsvg-convert -w 1024 -h 1024 adaptive-icon.svg -o adaptive-icon.png
# the web app (public/): home-screen and notification icons
rsvg-convert -w 512 -h 512 icon.svg -o ../public/icon-512.png
rsvg-convert -w 192 -h 192 icon.svg -o ../public/icon-192.png
rsvg-convert -w 180 -h 180 icon.svg -o ../public/apple-touch-icon.png
