# MD2PDF - Markdown to PDF Converter

A professional Markdown to PDF converter with beautiful formatting and Mermaid diagram support.

## Features

- ✨ Beautiful, modern, professional formatting
- 🔗 Full hyperlink support (internal and external)
- 📊 Mermaid diagram rendering
- 🎨 Syntax highlighting for code blocks
- 📝 Table of contents generation
- 🖼️ Image support
- 📄 Clean, readable output

## Installation

### Quick Setup (Recommended)

Run the setup script:
```bash
chmod +x setup.sh
./setup.sh
```

### Manual Setup

1. Create and activate a virtual environment:
```bash
python3 -m venv venv
source venv/bin/activate
```

2. Install Python dependencies:
```bash
pip install -r requirements.txt
```

3. Install Playwright browsers (for Mermaid rendering):
```bash
playwright install chromium
```

## Usage

Basic usage:
```bash
python md2pdf.py input.md -o output.pdf
```

With options:
```bash
python md2pdf.py input.md -o output.pdf --style dark --toc
```

### Options

- `-o, --output`: Output PDF file path (default: input filename with .pdf extension)
- `--style`: Style theme: `light` (default) or `dark`
- `--toc`: Generate table of contents
- `--no-mermaid`: Disable Mermaid diagram rendering

## Example

Create a markdown file `example.md`:

```markdown
# My Document

This is a **beautiful** document with [links](https://example.com).

## Mermaid Diagram

\`\`\`mermaid
graph TD
    A[Start] --> B{Decision}
    B -->|Yes| C[Option 1]
    B -->|No| D[Option 2]
\`\`\`

## Code Example

\`\`\`python
def hello_world():
    print("Hello, World!")
\`\`\`
```

Convert to PDF:
```bash
python md2pdf.py example.md
```

## License

MIT License

