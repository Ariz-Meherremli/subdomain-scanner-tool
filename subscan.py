#!/usr/bin/env python3
import os
import subprocess
import shutil
import sys
import argparse
import tempfile
import re
import platform
import tarfile
from urllib.parse import urlparse
from pathlib import Path
from collections import deque, defaultdict

try:
    import requests
except ImportError:
    print("[HATA] 'requests' kitabxanası tapılmadı. Zəhmət olmasa 'pip install requests' əmri ilə quraşdırın.")
    sys.exit(1)

# --- Alət Konfiqurasiyası ---
TOOLS = {
    # "go" açarı artıq burada olmayacaq, çünki Go-nun özünü idarə edirik.
    "assetfinder": {
        "install_command": "go install -v github.com/tomnomnom/assetfinder@latest",
    },
    "amass": {
        "install_command": "go install -v github.com/owasp-amass/amass/v4/...@master", # və ya @latest
    },
    "gau": {
        "install_command": "go install github.com/lc/gau/v2/cmd/gau@latest",
    },
    "httpx": {
        "install_command": "go install -v github.com/projectdiscovery/httpx/cmd/httpx@latest",
    },
}

# Rənglər
class bcolors:
    HEADER = '\033[95m'
    OKBLUE = '\033[94m'
    OKCYAN = '\033[96m'
    OKGREEN = '\033[92m'
    WARNING = '\033[93m'
    FAIL = '\033[91m'
    ENDC = '\033[0m'
    BOLD = '\033[1m'
    UNDERLINE = '\033[4m'

# Çap Funksiyaları
def print_info(message): print(f"{bcolors.OKBLUE}[INFO] {message}{bcolors.ENDC}")
def print_success(message): print(f"{bcolors.OKGREEN}[SUCCESS] {message}{bcolors.ENDC}")
def print_warning(message): print(f"{bcolors.WARNING}[WARNING] {message}{bcolors.ENDC}")
def print_error(message, exit_code=1):
    print(f"{bcolors.FAIL}[ERROR] {message}{bcolors.ENDC}")
    if exit_code is not None:
        sys.exit(exit_code)

# Go quraşdırılması üçün standart yer
DEFAULT_GO_INSTALL_DIR = Path.home() / ".local" / "go_install"
CUSTOM_GO_ROOT = DEFAULT_GO_INSTALL_DIR / "go" # Tarball açıldıqda 'go' qovluğu yaranır
CUSTOM_GO_BIN_DIR = CUSTOM_GO_ROOT / "bin"
GOPATH_BIN_DIR = Path.home() / "go" / "bin"


def run_command(command_list, capture_output=True, text=True, check_call=False, cwd=None, env=None):
    effective_env = os.environ.copy()
    if env:
        effective_env.update(env)
    
    print_info(f"İcra edilir: {' '.join(command_list)}")
    try:
        process = subprocess.run(command_list, capture_output=capture_output, text=text, check=check_call, cwd=cwd, env=effective_env)
        if process.returncode != 0 and not check_call:
             print_warning(f"Əmr {' '.join(command_list)} {process.returncode} ilə başa çatdı.")
             if process.stderr: print_warning(f"Stderr: {process.stderr.strip()}")
        return process
    except FileNotFoundError:
        print_error(f"Əmr tapılmadı: {command_list[0]}. PATH-inizi yoxlayın.")
    except subprocess.CalledProcessError as e:
        print_error(f"Əmr icra edilərkən xəta: {' '.join(command_list)}\n{e}")
        if e.stderr: print_error(f"Stderr: {e.stderr.strip()}")
        if e.stdout: print_error(f"Stdout: {e.stdout.strip()}") # Bəzi xətalar stdout-a yazıla bilər
    except Exception as e:
        print_error(f"Gözlənilməz bir xəta baş verdi '{' '.join(command_list)}' icra edilərkən: {e}")


def get_latest_go_version_tag():
    print_info("Ən son stabil Go versiyası əldə edilir...")
    try:
        response = requests.get("https://go.dev/dl/?mode=json&include=all", timeout=15)
        response.raise_for_status()
        versions_data = response.json()
        for v_info in versions_data:
            if v_info.get("stable"):
                version_tag = v_info.get("version") # "go1.x.y" formatında
                if version_tag and version_tag.startswith("go"):
                    print_success(f"Ən son stabil Go versiyası tapıldı: {version_tag}")
                    return version_tag
        print_warning("JSON məlumatından stabil Go versiyası tapılmadı. İlk versiya istifadə olunacaq.")
        if versions_data and versions_data[0].get("version"):
             return versions_data[0].get("version")
        print_error("Go versiya məlumatı əldə edilmədi.", exit_code=None)
        return None
    except requests.exceptions.RequestException as e:
        print_warning(f"Ən son Go versiyası API-dən əldə edilmədi (RequestException): {e}")
    except (ValueError, KeyError) as e:
        print_warning(f"Go versiyası JSON parse xətası: {e}")
    print_warning("Standart bir Go versiyasına qayıdıla bilmir. Əl ilə quraşdırma tələb oluna bilər.")
    return None


def install_go_automatically(shell_type):
    print_info("Go-nu avtomatik olaraq quraşdırmağa çalışılır...")
    
    go_version_tag = get_latest_go_version_tag()
    if not go_version_tag:
        print_error("Ən son Go versiyası müəyyən edilmədi. Əl ilə quraşdırma cəhd edin.", exit_code=None)
        return False

    os_type = platform.system().lower()
    arch = platform.machine()

    if arch == "x86_64": go_arch = "amd64"
    elif arch in ["aarch64", "arm64"]: go_arch = "arm64"
    else:
        print_error(f"Dəstəklənməyən arxitektura: {arch}. Go əl ilə quraşdırılmalıdır.", exit_code=None)
        return False

    if os_type not in ["linux", "darwin"]: # darwin macOS-dur
        print_error(f"Dəstəklənməyən əməliyyat sistemi: {os_type}. Go əl ilə quraşdırılmalıdır.", exit_code=None)
        return False

    download_url = f"https://go.dev/dl/{go_version_tag}.{os_type}-{go_arch}.tar.gz"
    
    DEFAULT_GO_INSTALL_DIR.mkdir(parents=True, exist_ok=True)
    go_tarball_path = DEFAULT_GO_INSTALL_DIR / f"{go_version_tag}.tar.gz"

    print_info(f"Go yüklənir: {download_url} -> {go_tarball_path}")
    try:
        response = requests.get(download_url, stream=True, timeout=300)
        response.raise_for_status()
        with open(go_tarball_path, "wb") as f:
            for chunk in response.iter_content(chunk_size=8192):
                f.write(chunk)
        print_success("Go tarball uğurla yükləndi.")

        print_info(f"Go {DEFAULT_GO_INSTALL_DIR} qovluğuna açılır...")
        if CUSTOM_GO_ROOT.exists(): # Köhnə quraşdırma qalıqları varsa təmizlə
            print_warning(f"Mövcud {CUSTOM_GO_ROOT} qovluğu silinir.")
            shutil.rmtree(CUSTOM_GO_ROOT)

        with tarfile.open(go_tarball_path, "r:gz") as tar:
            tar.extractall(path=DEFAULT_GO_INSTALL_DIR) # 'go' adlı bir qovluq yaradacaq
        print_success(f"Go uğurla {CUSTOM_GO_ROOT} qovluğuna quraşdırıldı.")
        
        os.remove(go_tarball_path) # Yüklənmiş tarball-u sil

        # PATH və GOROOT-u tənzimlə (cari sessiya və shell rc üçün)
        os.environ["GOROOT"] = str(CUSTOM_GO_ROOT)
        print_info(f"GOROOT tənzimləndi (cari sessiya): {os.environ['GOROOT']}")
        
        current_path = os.environ.get("PATH", "")
        if str(CUSTOM_GO_BIN_DIR) not in current_path:
            os.environ["PATH"] = str(CUSTOM_GO_BIN_DIR) + os.pathsep + current_path
            print_info(f"PATH yeniləndi (cari sessiya), xüsusi Go əlavə edildi: {CUSTOM_GO_BIN_DIR}")

        if not ensure_go_env_in_shell_rc(shell_type, custom_go_root_path=CUSTOM_GO_ROOT):
            print_warning("Shell RC faylı yenilənmədi. Go və Go alətləri üçün PATH-i əl ilə tənzimləməyiniz tələb oluna bilər.")
        
        go_exe_path = CUSTOM_GO_BIN_DIR / "go"
        if go_exe_path.exists() and os.access(go_exe_path, os.X_OK):
            print_success(f"Go quraşdırılması uğurlu görünür. Test edilir...")
            run_command([str(go_exe_path), "version"])
            return True
        else:
            print_error(f"Go quraşdırılmasından sonra {go_exe_path} tapılmadı.", exit_code=None)
            return False
    except Exception as e:
        print_error(f"Go quraşdırılması zamanı xəta: {e}", exit_code=None)
        return False


def ensure_go_env_in_shell_rc(shell_type, custom_go_root_path=None):
    if shell_type == "bash": rc_file_path = Path.home() / ".bashrc"
    elif shell_type == "zsh": rc_file_path = Path.home() / ".zshrc"
    else:
        print_warning(f"Dəstəklənməyən kabuk tipi: {shell_type}. Zəhmət olmasa PATH-inizi əl ilə yeniləyin.")
        return False

    rc_marker_start = "# BEGIN SubdomainScanner Go Env Block"
    rc_marker_end = "# END SubdomainScanner Go Env Block"
    
    new_rc_lines = [rc_marker_start]
    if custom_go_root_path and custom_go_root_path.exists():
        new_rc_lines.append(f'export GOROOT="{str(custom_go_root_path)}"')
        new_rc_lines.append(f'export PATH="$GOROOT/bin":"$HOME/go/bin":$PATH')
    else: # Yalnız $HOME/go/bin (GOPATH/bin)
        new_rc_lines.append(f'export PATH="$HOME/go/bin":$PATH')
    new_rc_lines.append(rc_marker_end)
    
    new_block_content = "\n".join(new_rc_lines) + "\n"

    try:
        original_content = ""
        if rc_file_path.exists():
            with open(rc_file_path, "r") as f:
                original_content = f.read()

        start_idx = original_content.find(rc_marker_start)
        end_idx = original_content.find(rc_marker_end)

        content_changed = False
        if start_idx != -1 and end_idx != -1 and start_idx < end_idx: # Blok artıq mövcuddur
            existing_block = original_content[start_idx : end_idx + len(rc_marker_end)]
            if existing_block.strip() != new_block_content.strip(): # Blok məzmunu fərqlidirsə yenilə
                pre_block = original_content[:start_idx]
                post_block = original_content[end_idx + len(rc_marker_end):]
                updated_content = pre_block + new_block_content + post_block
                content_changed = True
            else: # Məzmun eynidir
                updated_content = original_content
        else: # Blok yoxdur, sona əlavə et
            updated_content = original_content.rstrip() + "\n\n" + new_block_content
            content_changed = True
        
        if content_changed:
            with open(rc_file_path, "w") as f:
                f.write(updated_content)
            print_success(f"{rc_file_path} Go mühiti üçün yeniləndi/yaradıldı. Dəyişikliklərin təsirli olması üçün 'source {rc_file_path}' əmrini icra edin və ya yeni bir terminal açın.")
        else:
            print_info(f"Go PATH konfiqurasiyası {rc_file_path} daxilində artıq yenilənib.")
        
        # Cari sessiya üçün GOROOT və PATH-in düzgün olduğundan əmin ol
        if custom_go_root_path:
            if os.environ.get("GOROOT") != str(custom_go_root_path):
                os.environ["GOROOT"] = str(custom_go_root_path)
                print_info(f"Cari sessiya GOROOT yeniləndi: {os.environ['GOROOT']}")
            
            custom_bin = str(custom_go_root_path / "bin")
            if custom_bin not in os.environ.get("PATH", ""):
                os.environ["PATH"] = custom_bin + os.pathsep + os.environ.get("PATH", "")
                print_info(f"Cari sessiya PATH-ə xüsusi Go bin əlavə edildi: {custom_bin}")

        gopath_bin_str = str(GOPATH_BIN_DIR)
        if gopath_bin_str not in os.environ.get("PATH", ""):
            os.environ["PATH"] = gopath_bin_str + os.pathsep + os.environ.get("PATH", "")
            print_info(f"Cari sessiya PATH-ə GOPATH/bin əlavə edildi: {gopath_bin_str}")
            
        return True
    except Exception as e:
        print_warning(f"{rc_file_path} yenilənərkən və ya PATH tənzimlənərkən xəta: {e}")
        return False

def check_tool_installed(tool_name):
    """Bir alətin quraşdırılıb-quraşdırılmadığını yoxlayır (PATH-də və ya GOPATH/bin-də)."""
    if shutil.which(tool_name):
        return True
    tool_in_gopath_bin = GOPATH_BIN_DIR / tool_name
    if tool_in_gopath_bin.exists() and os.access(tool_in_gopath_bin, os.X_OK):
        return True
    return False


def setup_environment():
    print_info("Mühitin quraşdırılması yoxlanılır...")
    shell_choice = ""
    while shell_choice not in ["bash", "zsh"]:
        shell_choice = input(f"{bcolors.OKCYAN}PATH konfiqurasiyası üçün kabuk tipinizi daxil edin (bash/zsh): {bcolors.ENDC}").lower()

    go_executable_path = shutil.which("go")
    go_was_installed_by_script = False

    if not go_executable_path: # Sistem PATH-də Go yoxdur
        # Xüsusi quraşdırma yerini yoxla
        potential_custom_go_exe = CUSTOM_GO_BIN_DIR / "go"
        if potential_custom_go_exe.exists() and os.access(potential_custom_go_exe, os.X_OK):
            print_info(f"Bu alət tərəfindən əvvəllər quraşdırılmış Go tapıldı: {potential_custom_go_exe}")
            # Mühit dəyişənlərini (GOROOT, PATH) tənzimlə və shell rc-ni yoxla/yenilə
            ensure_go_env_in_shell_rc(shell_choice, custom_go_root_path=CUSTOM_GO_ROOT)
            go_executable_path = str(potential_custom_go_exe) # Artıq go_executable var
        else:
            print_warning("Go quraşdırılmayıb və ya PATH-də tapılmadı.")
            user_confirm = input(f"{bcolors.WARNING}Go-nu avtomatik olaraq {DEFAULT_GO_INSTALL_DIR} altına quraşdırmaq istəyirsiniz? (B/X): {bcolors.ENDC}").strip().lower()
            if user_confirm in ['b', 'beli', 'y', 'yes']:
                if install_go_automatically(shell_choice):
                    go_executable_path = str(CUSTOM_GO_BIN_DIR / "go")
                    go_was_installed_by_script = True
                    print_success(f"Go uğurla quraşdırıldı və tənzimləndi: {go_executable_path}")
                else:
                    print_error("Go avtomatik olaraq quraşdırılmadı. Zəhmət olmasa Go-nu əl ilə quraşdırın.")
            else:
                print_error("Go quraşdırılması rədd edildi. Alət davam edə bilməz.")
    
    if go_executable_path:
        print_success(f"Go istifadə edilə bilər: {go_executable_path}")
        run_command([go_executable_path, "version"]) # Quraşdırılmış Go-nun versiyasını göstərək
        # Əgər Go sistemdə artıq quraşdırılıbsa və biz quraşdırmamışıqsa, yenə də shell rc-ni $HOME/go/bin üçün yoxlamalıyıq.
        if not go_was_installed_by_script and not (CUSTOM_GO_ROOT.exists() and str(CUSTOM_GO_ROOT) == os.environ.get("GOROOT")):
             ensure_go_env_in_shell_rc(shell_choice, custom_go_root_path=None) # Yalnız GOPATH/bin üçün
    else:
        print_error("Go tapılmadı. Quraşdırma addımları uğursuz oldu.")

    # Digər alətlərin quraşdırılması
    print_info("Digər Go alətlərinin quraşdırılması yoxlanılır...")
    for tool_name, config in TOOLS.items():
        if check_tool_installed(tool_name):
            print_success(f"{tool_name} quraşdırılıb.")
        else:
            print_warning(f"{tool_name} quraşdırılmayıb və ya PATH-də deyil. Quraşdırılır...")
            # go install əmrini hazırlayarkən GOROOT və cari PATH-in istifadəsini təmin et
            # run_command bunu os.environ-dan alacaq şəkildə tənzimlənib.
            install_cmd_list = config["install_command"].split()
             # İlk element "go" olmalıdır, PATH-dəki go-nu istifadə edəcək.
            if install_cmd_list[0] != "go": # Gözlənilməz vəziyyət
                print_warning(f"{tool_name} üçün quraşdırma əmri 'go' ilə başlamır: {config['install_command']}")
                install_cmd_list.insert(0, shutil.which("go") or "go") # PATH-dəki go-nu və ya sadəcə "go"-nu əlavə et
            
            # Lazımi mühit dəyişənləri (GOROOT, GOPATH (adətən standart), PATH)
            # `go install` üçün GOPATH-ın tənzimlənməsi vacib ola bilər, lakin adətən $HOME/go fərz edilir.
            # `go env GOPATH` ilə yoxlana bilər.
            # Bizim `ensure_go_env_in_shell_rc` və `os.environ` yeniləmələrimiz kifayət olmalıdır.

            process = run_command(install_cmd_list, check_call=False) # check_call=False, xətaları əl ilə idarə etmək üçün
            if process and process.returncode == 0:
                if check_tool_installed(tool_name):
                    print_success(f"{tool_name} uğurla quraşdırıldı.")
                else:
                    # Bəzən go install uğurlu olur, lakin PATH dərhal əks olunmur və ya fərqli yerə quraşdırır (nadir)
                    print_error(f"{tool_name} quraşdırıldı, lakin PATH-də tapılmadı. Zəhmət olmasa '$HOME/go/bin' qovluğunun PATH-inizdə olduğundan əmin olun və terminalı yenidən başladın.", exit_code=None)
            else:
                print_error(f"{tool_name} quraşdırılması uğursuz oldu. Çıxış yuxarıda ola bilər. Əl ilə quraşdırmağı cəhd edin: {config['install_command']}", exit_code=None)
                # Əgər bir alət quraşdırılmırsa, skriptin davam etməsi problem yarada bilər.
                # İstifadəçidən soruşmaq və ya birbaşa çıxmaq daha yaxşı ola bilər. Hələlik davam edir.


def extract_subdomains_from_gau(output_text, target_domain_main_part):
    subdomains = set()
    # target_domain_main_part example.com olarsa, sub.example.com və ya example.com-u axtarırıq.
    for line in output_text.splitlines():
        try:
            parsed_url = urlparse(line)
            hostname = parsed_url.hostname
            if hostname:
                # Birbaşa uyğunluq və ya alt domen olma vəziyyəti
                if hostname == target_domain_main_part or hostname.endswith(f".{target_domain_main_part}"):
                    subdomains.add(hostname)
        except Exception:
            continue
    return subdomains

def run_enumeration_tools(domain_to_scan, root_target_domain, all_discovered_subdomains):
    print_info(f"{bcolors.BOLD}{domain_to_scan}{bcolors.ENDC} üçün subdomenlər skan edilir (Əsas hədəf: {root_target_domain})...")
    current_findings = set()
    # Əsas domenin .com, .org kimi hissəsini götürək (məsələn: example.com)
    # Bu, gau kimi alətlərin əlaqəsiz domenləri gətirməsinin qarşısını almaq üçündür
    # root_target_domain_parts = root_target_domain.split('.')
    # if len(root_target_domain_parts) >= 2:
    #     target_domain_main_part = f"{root_target_domain_parts[-2]}.{root_target_domain_parts[-1]}"
    # else:
    #     target_domain_main_part = root_target_domain
    # Yuxarıdakı məntiq root_target_domain ilə artıq təmin edilir.

    # Assetfinder
    try:
        # Assetfinder üçün tam domain_to_scan istifadə edilir.
        process = run_command(["assetfinder", "--subs-only", domain_to_scan])
        if process and process.stdout:
            found = {line.strip() for line in process.stdout.splitlines() if line.strip() and (line.strip() == root_target_domain or line.strip().endswith(f".{root_target_domain}"))}
            print_info(f"Assetfinder ({domain_to_scan}) -> {len(found)} potensial nəticə.")
            current_findings.update(found)
    except Exception as e: print_warning(f"Assetfinder ({domain_to_scan}) icra edilərkən xəta: {e}")

    # Amass (passiv)
    try:
        # Amass üçün də tam domain_to_scan istifadə edilir.
        process = run_command(["amass", "enum", "-passive", "-d", domain_to_scan, "-silent"]) # nolocaldb cache'i zorlamaz
        if process and process.stdout:
            found = {line.strip() for line in process.stdout.splitlines() if line.strip() and (line.strip() == root_target_domain or line.strip().endswith(f".{root_target_domain}"))}
            print_info(f"Amass (passiv) ({domain_to_scan}) -> {len(found)} potensial nəticə.")
            current_findings.update(found)
    except Exception as e: print_warning(f"Amass (passiv) ({domain_to_scan}) icra edilərkən xəta: {e}")

    # GAU (Get All URLs)
    try:
        # Gau üçün də tam domain_to_scan istifadə edilir.
        process = run_command(["gau", "--subs", "--providers", "wayback,otx,commoncrawl,urlscan", domain_to_scan]) # daha çox provider
        if process and process.stdout:
            # gau_subdomains, root_target_domain-ə aid olmalıdır
            gau_subdomains = extract_subdomains_from_gau(process.stdout, root_target_domain)
            print_info(f"Gau ({domain_to_scan}) -> {len(gau_subdomains)} potensial subdomen.")
            current_findings.update(gau_subdomains)
    except Exception as e: print_warning(f"Gau ({domain_to_scan}) icra edilərkən xəta: {e}")
    
    final_current_findings = set()
    valid_hostname_pattern = re.compile(r"^(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)*[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?$")

    for sub in current_findings:
        sub = sub.strip().strip('.').lower()
        if not sub or "*" in sub: continue
        if not valid_hostname_pattern.match(sub):
            print_warning(f"Yanlış hostname formatı ötürülür: {sub}")
            continue
        # Yalnız əsas hədəf domen və ya onun bir alt domeninidirsə əlavə et
        if sub == root_target_domain or sub.endswith(f".{root_target_domain}"):
            final_current_findings.add(sub)
        # əks halda:
        #     print_warning(f"Əhatə dairəsindən kənar domen ({sub}) nəzərə alınmadı (Əsas hədəf: {root_target_domain})")


    newly_added = final_current_findings - all_discovered_subdomains
    all_discovered_subdomains.update(final_current_findings)
    return newly_added


def recursive_subdomain_scan(initial_domain):
    all_found_subdomains = set()
    domains_to_scan_queue = deque()

    # İlkin domenin təmizlənməsi (məsələn: http://example.com -> example.com)
    parsed_initial = urlparse(f"//{initial_domain}" if not initial_domain.startswith(("http://", "https://")) else initial_domain)
    clean_initial_domain = parsed_initial.hostname
    if not clean_initial_domain:
        print_error(f"Yanlış başlanğıc domenu: {initial_domain}")
        return [] # Boş siyahı qaytar, proqram sona çatacaq

    print_info(f"Təmizlənmiş əsas hədəf domenu: {clean_initial_domain}")

    all_found_subdomains.add(clean_initial_domain)
    domains_to_scan_queue.append(clean_initial_domain)
    
    scanned_for_recursion = set() 
    max_recursion_depth = 5 # Çox dərin wildcard-ların qarşısını almaq üçün bir limit. sub.sub.sub.target.com
    max_total_scans = 5000 # Ümumi skan sayı üçün bir limit
    scans_done = 0

    while domains_to_scan_queue and scans_done < max_total_scans:
        scans_done += 1
        target_subdomain_to_scan = domains_to_scan_queue.popleft()

        if target_subdomain_to_scan in scanned_for_recursion:
            continue
        
        # Dərinlik yoxlanışı: target.com -> 0, sub1.target.com -> 1, sub2.sub1.target.com -> 2
        depth = target_subdomain_to_scan.count('.') - clean_initial_domain.count('.')
        if depth > max_recursion_depth:
            print_warning(f"Maksimum rekursiya dərinliyinə ({max_recursion_depth}) çatıldı: {target_subdomain_to_scan}. Daha çox alt domen skan edilməyəcək.")
            scanned_for_recursion.add(target_subdomain_to_scan) # Bunu təkrar emal etməmək üçün əlavə et
            continue

        print_info(f"Rekursiv skanlama ({depth}. səviyyə): {bcolors.BOLD}{target_subdomain_to_scan}{bcolors.ENDC} (Növbədə: {len(domains_to_scan_queue)}, Ümumi tapılan: {len(all_found_subdomains)})")
        
        # `clean_initial_domain`-i `root_target_domain` kimi ötür
        newly_discovered_for_target = run_enumeration_tools(target_subdomain_to_scan, clean_initial_domain, all_found_subdomains)
        scanned_for_recursion.add(target_subdomain_to_scan)

        for new_sub in newly_discovered_for_target:
            if new_sub not in scanned_for_recursion and new_sub not in domains_to_scan_queue:
                # Əhatə dairəsi yoxlanışı artıq run_enumeration_tools daxilində edilir
                domains_to_scan_queue.append(new_sub)
        
        if scans_done >= max_total_scans:
            print_warning(f"Maksimum ümumi skan sayına ({max_total_scans}) çatıldı. Rekursiya dayandırılır.")

    return sorted(list(all_found_subdomains))


def run_httpx_scan(subdomains_list, output_dir, target_domain):
    if not subdomains_list:
        print_warning("HTTPX skanlaması üçün subdomen tapılmadı.")
        return {}

    print_info(f"{len(subdomains_list)} subdomen/domen üzərində HTTPX ilə aktivlik yoxlanışı edilir...")
    
    httpx_input_file = output_dir / f"{target_domain}_httpx_input.txt"
    with open(httpx_input_file, "w") as f:
        for sub in subdomains_list:
            f.write(sub + "\n")
    
    httpx_output_json_file = output_dir / f"{target_domain}_httpx_output.json"
    
    live_results = {}
    try:
        command = [
            "httpx",
            "-l", str(httpx_input_file),
            "-json", # JSON çıxışı daha asan parse edilir
            "-o", str(httpx_output_json_file),
            "-silent",
            "-status-code", # JSON çıxışında artıq olacaq, amma yenə də
            "-tech-detect", # Texnologiya aşkarlanması (könüllü, JSON-da olur)
            "-title",       # Səhifə başlığı (JSON-da olur)
            "-timeout", "10",
            "-threads", "50",
            "-retries", "1",
            "-follow-redirects",
            "-random-agent" # User agent təsadüfi seçilsin
        ]
        print_info(f"HTTPX əmri: {' '.join(command)}")
        run_command(command, capture_output=False) # httpx öz faylına yazacaq, çıxışı tutmağa ehtiyac yoxdur
        
        if httpx_output_json_file.exists():
            print_success(f"HTTPX JSON çıxışı buraya yaddaşa yazıldı: {httpx_output_json_file}")
            with open(httpx_output_json_file, "r") as f_json:
                for line in f_json: # httpx JSON çıxışını sətirbəsətir yazır
                    try:
                        data = json.loads(line.strip())
                        url = data.get("url")
                        status_code = data.get("status_code")
                        if url and status_code is not None: # status_code 0 ola bilər (qoşulma xətası)
                            # Biz yalnız uğurlu və ya məlum HTTP xətalarını (4xx, 5xx) nəzərə alaq.
                            # 0 və ya mənfi dəyərlər adətən qoşulma problemləridir.
                            # Tələb "hansı ölü deyilsə aktiv olsun kifayətdir" dediyi üçün bütün status kodlarını götürə bilərik.
                            live_results[url] = status_code
                    except json.JSONDecodeError:
                        print_warning(f"Yanlış JSON sətri httpx çıxışında: {line.strip()}")
                    except Exception as e:
                        print_warning(f"HTTPX JSON sətri emal edilərkən xəta: {e} - Sətir: {line.strip()}")
        else:
            print_warning(f"HTTPX çıxış faylı ({httpx_output_json_file}) yaradılmadı.")
            
    except Exception as e:
        print_error(f"HTTPX skanlaması zamanı xəta: {e}")
    # finally:
        # if httpx_input_file.exists(): os.remove(httpx_input_file) # Müvəqqəti faylı saxlaya bilərik debug üçün

    return live_results


def main():
    parser = argparse.ArgumentParser(description="Hərtərəfli Subdomen və Wildcard Skanlama Aləti")
    parser.add_argument("domain", help="Skan ediləcək əsas domen (məsələn: example.com)")
    parser.add_argument("--output-dir", default="scan_results", help="Skan nəticələrinin yaddaşa yazılacağı qovluq")
    args = parser.parse_args()

    target_domain_raw = args.domain.strip()
    if not target_domain_raw:
        print_error("Düzgün bir domen daxil edilmədi.")

    # Əsas domenin təmizlənməsi (məsələn: http://example.com -> example.com)
    parsed_initial_main = urlparse(f"//{target_domain_raw}" if not target_domain_raw.startswith(("http://", "https://")) else target_domain_raw)
    target_domain = parsed_initial_main.hostname
    if not target_domain:
        print_error(f"Yanlış əsas domen formatı: {target_domain_raw}")
        return

    print_header = f"""
{bcolors.HEADER}====================================================
 Hərtərəfli Subdomen və Wildcard Skanlama Aləti
 Hədəf Domen: {target_domain}
===================================================={bcolors.ENDC}"""
    print(print_header)

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    print_info(f"Nəticələr buraya yaddaşa yazılacaq: {output_dir.resolve()}")

    # `json` modulunu burada import edək, yalnız httpx nəticələri üçün lazımdır.
    # `setup_environment` öncəsi import edilərsə və JSON ilə bağlı bir problem olarsa,
    # `requests` import xətası kimi erkən çıxış edə bilər.
    global json
    import json

    setup_environment() # Go və digər alətləri quraşdırır/yoxlayır

    print_info(f"'{target_domain}' üçün geniş əhatəli subdomen skanlaması başladılır...")
    all_subdomains = recursive_subdomain_scan(target_domain)

    if not all_subdomains:
        print_warning(f"'{target_domain}' üçün heç bir subdomen tapılmadı.")
        sys.exit(0)

    print_success(f"Cəmi {len(all_subdomains)} unikal potensial subdomen/domen tapıldı.")
    
    all_subs_file = output_dir / f"{target_domain}_all_discovered.txt"
    with open(all_subs_file, "w") as f:
        for sub in all_subdomains:
            f.write(sub + "\n")
    print_info(f"Tapılan bütün potensial subdomenlər buraya yaddaşa yazıldı: {all_subs_file}")

    live_domains_with_codes = run_httpx_scan(all_subdomains, output_dir, target_domain)

    if not live_domains_with_codes:
        print_warning("Heç bir canlı domen/subdomen tapılmadı.")
        sys.exit(0)

    print_success(f"Cəmi {len(live_domains_with_codes)} canlı domen/subdomen tapıldı.")

    results_by_status_code = defaultdict(list)
    for url, code in live_domains_with_codes.items():
        results_by_status_code[code].append(url)

    print(f"\n{bcolors.HEADER}--- HTTPX SKAN NƏTİCƏLƏRİ (Status Koduna Görə Qruplaşdırılmış) ---{bcolors.ENDC}")
    
    httpx_results_file_by_code = output_dir / f"{target_domain}_httpx_live_by_code.txt"
    with open(httpx_results_file_by_code, "w") as f_out:
        for code in sorted(results_by_status_code.keys()):
            urls_for_code = sorted(results_by_status_code[code])
            header_line = f"\n--- HTTP Status Kodu: {code} ({len(urls_for_code)} ədəd) ---"
            f_out.write(header_line + "\n")
            print(f"{bcolors.OKCYAN}{header_line}{bcolors.ENDC}")
            for url in urls_for_code:
                f_out.write(f"{url}\n")
                print(f"{bcolors.OKGREEN}{url}{bcolors.ENDC}")
    print_info(f"HTTPX nəticələri (status koduna görə) buraya yaddaşa yazıldı: {httpx_results_file_by_code}")

    print(f"\n{bcolors.BOLD}Skanlama başa çatdı.{bcolors.ENDC}")

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print_warning("\nİstifadəçi tərəfindən əməliyyat dayandırıldı.")
        sys.exit(0)
    except Exception as e:
        print_error(f"Əsas proqramda gözlənilməz bir xəta baş verdi: {e}", exit_code=1)