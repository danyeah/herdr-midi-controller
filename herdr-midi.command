#!/bin/bash
cd "$(dirname "$0")"

if [ ! -f config.toml ]; then
    echo "config.toml non trovato, copio config.example.toml..."
    cp config.example.toml config.toml
fi

.venv/bin/herdr-midi run

echo
echo "--- herdr-midi terminato. Premi invio per chiudere. ---"
read -r
