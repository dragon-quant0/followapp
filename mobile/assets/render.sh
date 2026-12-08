#!/bin/sh
# The app icons from their SVG sources (needs rsvg-convert, librsvg); the PNGs
# are committed, the builds do not render them.
set -eu
cd "$(dirname "$0")"
rsvg-convert -w 1024 -h 1024 icon.svg -o icon.png
rsvg-convert -w 1024 -h 1024 adaptive-icon.svg -o adaptive-icon.png
