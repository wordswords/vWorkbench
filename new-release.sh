#!/bin/bash

set -e
set -x

sudo rm -rf ~/.local/share/vworkbench/bundle ~/.local/share/vworkbench/local-deployment.json
./deploy.sh

