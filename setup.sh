#!/bin/bash
# Setup script for MD2PDF

set -e

echo "🚀 Setting up MD2PDF..."

# Create virtual environment
if [ ! -d "venv" ]; then
    echo "📦 Creating virtual environment..."
    python3 -m venv venv
fi

# Activate virtual environment
echo "⚡ Activating virtual environment..."
source venv/bin/activate

# Install Python dependencies
echo "📥 Installing Python dependencies..."
pip install --upgrade pip
pip install -r requirements.txt

# Install Playwright browsers
echo "🌐 Installing Playwright browsers..."
playwright install chromium

echo "✅ Setup complete!"
echo ""
echo "To use MD2PDF:"
echo "  1. Activate the virtual environment: source venv/bin/activate"
echo "  2. Run: python3 md2pdf.py your-file.md"
echo ""
echo "Example: python3 md2pdf.py example.md --toc"

