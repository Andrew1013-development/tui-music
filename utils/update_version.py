from toml import load, dump
from datetime import date

def print_version(version_dict: dict[str, str | int]):
    print(f"Version: {config["build"]["version"]}")
    print(f"Revision: {config["build"]["revision"]}")
    print(f"Build number: {config["build"]["number"]}")
    print(f"Build flag: {config["build"]["flag"]}")
    print(f"Version string: {config["build"]["version"]}-{config["build"]["revision"]}-{config["build"]["number"]}-{config["build"]["flag"]}")

def update_version():
    config["build"]["number"] = (date.today() - date(2025, 12, 7)).days

if __name__ == "__main__":
    config = load("../config.toml")
    
    print("===== CURRENT VERSION INFORMATION =====")
    print_version(config["build"])
    print("===== END OF CURRENT VERSION INFORMATION =====")
    
    print("Updating versioning information...")
    update_version()
    with open("../config.toml", "w") as f:
        dump(config, f)
    
