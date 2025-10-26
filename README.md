## Introduction

This powerful script is designed to fully automate the reconnaissance phase of Penetration Testing and Bug Bounty hunting. It integrates industry-leading Go-based tools to perform deep, recursive subdomain searches on a target domain and verifies the liveness of all discovered hosts.

## 🌟 Key Features

*   **Go Environment Automation:** Automatically installs the Go programming language environment (if not present) and configures the necessary PATH variables (in `.bashrc` or `.zshrc`).
*   **Toolset Management:** Installs and automates the execution of essential reconnaissance tools:
    *   `assetfinder`
    *   `amass` (Deep passive mode search)
    *   `gau` (Get All URLs – Subdomain extraction from archival data)
    *   `httpx` (Live host and status code verification)
*   **Deep Recursive Scanning:** Performs iterative (recursive) searches on newly found subdomains, enabling the discovery of elusive Wildcard and deep-level hostnames (e.g., `sub2.sub1.target.com`).
*   **Results Prioritization:** Groups `httpx` output based on HTTP status codes, allowing the user to focus immediately on high-value results like `200 OK`, `302 Found`, or `403 Forbidden`.

## 🛠️ Installation

The script only requires Python 3 and the `requests` library. All other heavy-duty reconnaissance tools are automatically managed and installed by the script during the **first run**.

### 1. Initial Requirements

```bash
# Clone the repository
git clone https://github.com/Ariz-Meherremli/subdomain-scanner-tool.git
cd subdomain-scanner-tool

# Install Python dependencies using requirements.txt
pip install -r requirements.txt
(Note: Ensure your requirements.txt file contains requests for this step.)
2. Automatic Go Environment Setup
When you run the script for the first time, it will prompt you for your shell type (bash/zsh). This is crucial for properly setting up Go's GOROOT and updating the PATH environment variables in your ~/.bashrc or ~/.zshrc file for future sessions.
💡 Usage
The script operates with a simple syntax, primarily accepting one main argument.
Syntax
code
Bash
python3 scanner.py <TARGET_DOMAIN> [--output-dir OUTPUT_DIRECTORY]
Argument	Description	Default Value
domain	The main domain to be scanned (e.g., example.com). Required.	None
--output-dir	The directory where scan results (TXT/JSON files) will be saved.	scan_results
Examples
1. Basic Scan
code
Bash
# Results will be saved to the default 'scan_results' directory
python3 scanner.py metasploit.com
2. Scan with Custom Output Directory
code
Bash
# Results will be saved to the 'metasploit_recon' directory
python3 scanner.py metasploit.com --output-dir metasploit_recon
⚙️ Tool Workflow (How It Works)
Environment Check: The setup_environment() function ensures Go and the necessary Go tools are installed and configured in the PATH.
Recursive Discovery:
The core domain is added to a processing queue.
The run_enumeration_tools() function executes Amass, Assetfinder, and GAU.
Output from each tool is cleaned, filtered to the target scope, and new, unique subdomains are added back to the queue for recursive scanning (up to a limit of 5 depth levels/5000 total scans).
Liveness Check: All collected subdomains are passed to HTTPX.
HTTPX quickly gathers URL, Status Code, Title, and Technology data in JSON format.
Result Logging:
All discovered subdomains are written to [domain]_all_discovered.txt.
All active URLs are grouped by status code and logged to [domain]_httpx_live_by_code.txt.
📄 Output Files
The primary output files generated during the scan:
Example Filename	Content Description
example.com_all_discovered.txt	The complete list of all potential subdomains discovered via Amass, assetfinder, and gau.
example.com_httpx_output.json	The raw JSON data collected by HTTPX for every live host.
example.com_httpx_live_by_code.txt	A clean, prioritized list of active URLs grouped by their HTTP status codes (200, 302, 403, 500, etc.).
⚠️ Disclaimer
This tool is strictly for educational purposes, ethical hacking training, and auditing systems for which you have explicit, authorized permission. Unauthorized reconnaissance or scanning against third-party systems is illegal and strictly prohibited by local and international laws. The user is solely responsible for any misuse of this tool.