from toml import load, dump
from datetime import date

def print_version(version_dict: dict[str, str | int]):
    print(f"Version: {version_dict["version"]}")
    print(f"Revision: {version_dict["revision"]}")
    print(f"Build number: {version_dict["number"]}")
    print(f"Build flag: {version_dict["flag"]}")
    print(f"Version string: {version_dict["version"]}-{version_dict["revision"]}-{version_dict["number"]}-{version_dict["flag"]}")

def update_version():
    config["build"]["number"] = (date.today() - date(2025, 12, 7)).days

if __name__ == "__main__":
    config = load("config.toml")
    
    print("===== CURRENT VERSION INFORMATION =====")
    print_version(config["build"])
    print("===== END OF CURRENT VERSION INFORMATION =====")
    
    print("Updating versioning information...")
    update_version()
    with open("../config.toml", "w") as f:
        dump(config, f)
    
