#!/bin/bash
set -e

echo "Setting up Lyftr AI Universal Website Scraper..."

# Create/activate virtual environment
if [ ! -d ".venv" ]; then
    echo "Creating virtual environment..."
    python3 -m venv .venv
fi

echo "Activating virtual environment..."
source .venv/bin/activate

# Install dependencies
echo "Installing dependencies..."
pip install --upgrade pip
pip install -r requirements.txt

# Install playwright browsers
echo "Installing playwright browsers..."
playwright install

echo "Starting server on http://localhost:8000"
uvicorn main:app --host 0.0.0.0 --port 8000