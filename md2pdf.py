#!/usr/bin/env python3
"""
MD2PDF - Professional Markdown to PDF Converter
Supports beautiful formatting, Mermaid diagrams, and hyperlinks
"""

import argparse
import base64
import os
import re
import sys
import tempfile
from pathlib import Path

import markdown
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright
from weasyprint import HTML, CSS


class MermaidRenderer:
    """Render Mermaid diagrams to PNG using Playwright"""
    
    def __init__(self):
        self.playwright = None
        self.browser = None
        self.page = None
    
    def __enter__(self):
        """Initialize Playwright browser"""
        self.playwright = sync_playwright().start()
        self.browser = self.playwright.chromium.launch()
        # Create page with high resolution viewport optimized for A2 portrait pages
        # A2 width after margins ~360mm, height ~534mm available
        # Using 3600x4800px at 4x scale = 14400x19200 effective pixels
        self.page = self.browser.new_page(
            viewport={'width': 3600, 'height': 4800},
            device_scale_factor=4  # 4x resolution for high quality that fits on page
        )
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        """Cleanup Playwright resources"""
        if self.browser:
            self.browser.close()
        if self.playwright:
            self.playwright.stop()
    
    def render_diagram(self, mermaid_code):
        """Render a Mermaid diagram to PNG and return base64 encoded string"""
        html_content = f"""
        <!DOCTYPE html>
        <html>
        <head>
            <script src="https://cdn.jsdelivr.net/npm/mermaid@10/dist/mermaid.min.js"></script>
            <style>
                body {{
                    margin: 0;
                    padding: 80px;
                    background: white;
                    display: flex;
                    justify-content: center;
                    align-items: center;
                    min-height: 100vh;
                }}
                #diagram {{
                    max-width: 100%;
                    font-size: 32px;
                }}
                #diagram svg {{
                    max-width: 100%;
                    height: auto;
                }}
                #diagram svg text {{
                    font-size: 32px !important;
                }}
            </style>
        </head>
        <body>
            <div id="diagram" class="mermaid">
{mermaid_code}
            </div>
            <script>
                mermaid.initialize({{ 
                    startOnLoad: true,
                    theme: 'default',
                    securityLevel: 'loose',
                    fontSize: 32,
                    flowchart: {{
                        useMaxWidth: true,
                        htmlLabels: true,
                        curve: 'basis',
                        padding: 50,
                        nodeSpacing: 100,
                        rankSpacing: 100
                    }},
                    sequence: {{
                        useMaxWidth: true,
                        diagramMarginX: 80,
                        diagramMarginY: 60,
                        boxMargin: 20,
                        width: 300,
                        height: 80,
                        boxTextMargin: 10
                    }},
                    themeVariables: {{
                        fontSize: '32px',
                        fontFamily: 'Arial, sans-serif'
                    }}
                }});
            </script>
        </body>
        </html>
        """
        
        self.page.set_content(html_content)
        self.page.wait_for_selector('.mermaid svg', timeout=10000)
        
        # Get the SVG element and its dimensions
        diagram_element = self.page.query_selector('#diagram')
        # Take maximum quality screenshot with device scale factor
        screenshot_bytes = diagram_element.screenshot(
            type='png',
            scale='device',  # Use device scale factor (4x for high resolution)
            omit_background=False
        )
        
        return base64.b64encode(screenshot_bytes).decode('utf-8')


class MarkdownToPDF:
    """Convert Markdown to professionally formatted PDF"""
    
    def __init__(self, style='light', enable_toc=False, enable_mermaid=True):
        self.style = style
        self.enable_toc = enable_toc
        self.enable_mermaid = enable_mermaid
        self.mermaid_diagrams = []
    
    def extract_mermaid_blocks(self, md_content):
        """Extract Mermaid code blocks from markdown"""
        # Pattern to match ```mermaid ... ``` blocks
        pattern = r'```mermaid\n(.*?)```'
        matches = re.finditer(pattern, md_content, re.DOTALL)
        
        diagrams = []
        for match in matches:
            diagrams.append({
                'full_match': match.group(0),
                'code': match.group(1).strip()
            })
        
        return diagrams
    
    def replace_mermaid_with_images(self, html_content, diagram_images):
        """Replace Mermaid code blocks with rendered images in HTML"""
        soup = BeautifulSoup(html_content, 'html.parser')
        
        # Find all code blocks with mermaid class
        code_blocks = soup.find_all('code', class_='language-mermaid')
        
        for idx, code_block in enumerate(code_blocks):
            if idx < len(diagram_images):
                # Create image element
                img_tag = soup.new_tag('img', 
                    src=f"data:image/png;base64,{diagram_images[idx]}")
                
                # Create wrapper div
                div = soup.new_tag('div', **{'class': 'mermaid-diagram'})
                div.append(img_tag)
                
                # Replace the pre > code structure
                pre_tag = code_block.parent
                pre_tag.replace_with(div)
        
        return str(soup)
    
    def convert(self, md_file, output_file=None):
        """Convert Markdown file to PDF"""
        
        # Read markdown file
        md_path = Path(md_file)
        if not md_path.exists():
            raise FileNotFoundError(f"Markdown file not found: {md_file}")
        
        with open(md_path, 'r', encoding='utf-8') as f:
            md_content = f.read()
        
        # Extract Mermaid diagrams
        mermaid_diagrams = []
        diagram_images = []
        
        if self.enable_mermaid:
            mermaid_diagrams = self.extract_mermaid_blocks(md_content)
            
            if mermaid_diagrams:
                print(f"Found {len(mermaid_diagrams)} Mermaid diagram(s), rendering...")
                with MermaidRenderer() as renderer:
                    for idx, diagram in enumerate(mermaid_diagrams):
                        print(f"  Rendering diagram {idx + 1}/{len(mermaid_diagrams)}...")
                        try:
                            img_data = renderer.render_diagram(diagram['code'])
                            diagram_images.append(img_data)
                        except Exception as e:
                            print(f"  Warning: Failed to render diagram {idx + 1}: {e}")
                            # Add placeholder
                            diagram_images.append("")
        
        # Configure Markdown extensions
        extensions = [
            'markdown.extensions.fenced_code',
            'markdown.extensions.tables',
            'markdown.extensions.nl2br',
            'markdown.extensions.sane_lists',
            'markdown.extensions.toc',  # Always enable TOC for heading IDs and internal links
        ]
        
        extension_configs = {
            'markdown.extensions.toc': {
                'permalink': False,  # Don't add permalink symbols
                'toc_depth': '1-6',  # Include all heading levels
            }
        }
        
        # Convert Markdown to HTML
        md = markdown.Markdown(extensions=extensions, extension_configs=extension_configs)
        html_content = md.convert(md_content)
        
        # Replace Mermaid blocks with images
        if self.enable_mermaid and diagram_images:
            html_content = self.replace_mermaid_with_images(html_content, diagram_images)
        
        # Add auto-generated TOC if enabled (manual TOC in markdown will work regardless)
        toc_html = ""
        if self.enable_toc and hasattr(md, 'toc') and md.toc:
            toc_html = f'<div class="toc"><h2>Table of Contents</h2>{md.toc}</div>'
        
        # Load CSS
        css_path = Path(__file__).parent / 'styles.css'
        with open(css_path, 'r', encoding='utf-8') as f:
            css_content = f.read()
        
        # Build complete HTML document
        full_html = f"""
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="UTF-8">
            <title>{md_path.stem}</title>
        </head>
        <body>
            {toc_html}
            {html_content}
        </body>
        </html>
        """
        
        # Determine output file
        if output_file is None:
            output_file = md_path.with_suffix('.pdf')
        
        output_path = Path(output_file)
        
        # Convert HTML to PDF
        print(f"Converting to PDF: {output_path}")
        html_obj = HTML(string=full_html, base_url=str(md_path.parent))
        css_obj = CSS(string=css_content)
        html_obj.write_pdf(output_path, stylesheets=[css_obj])
        
        print(f"✓ Successfully created: {output_path}")
        return output_path


def main():
    """Main CLI entry point"""
    parser = argparse.ArgumentParser(
        description='Convert Markdown to beautifully formatted PDF with Mermaid support',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s document.md
  %(prog)s document.md -o output.pdf
  %(prog)s document.md --toc --style light
        """
    )
    
    parser.add_argument('input', help='Input Markdown file')
    parser.add_argument('-o', '--output', help='Output PDF file (default: input filename with .pdf extension)')
    parser.add_argument('--style', choices=['light', 'dark'], default='light', 
                       help='Style theme (default: light)')
    parser.add_argument('--toc', action='store_true', 
                       help='Generate table of contents')
    parser.add_argument('--no-mermaid', action='store_true',
                       help='Disable Mermaid diagram rendering')
    
    args = parser.parse_args()
    
    try:
        converter = MarkdownToPDF(
            style=args.style,
            enable_toc=args.toc,
            enable_mermaid=not args.no_mermaid
        )
        converter.convert(args.input, args.output)
        return 0
    except Exception as e:
        import traceback
        print(f"Error: {e}", file=sys.stderr)
        traceback.print_exc()
        return 1


if __name__ == '__main__':
    sys.exit(main())

