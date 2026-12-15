"""Install per-user LaunchAgents with paths independent of the source checkout."""
import os
import plistlib
import shutil
import subprocess
import sys
import time
from pathlib import Path

os.umask(0o077)
HOME = Path.home()
support = HOME / "Library/Application Support/FlowType"
agents = HOME / "Library/LaunchAgents"
logs = HOME / "Library/Logs/FlowType"
app = HOME / "Applications/FlowType.app"
python = support / "venv/bin/python"
service = support / "service"
project = Path(__file__).resolve().parents[1]
domain = f"gui/{os.getuid()}"
jobs = {
    "service": dict(ProgramArguments=[str(python), "-u", str(service / "server.py")],
                    WorkingDirectory=str(service), KeepAlive=True, RunAtLoad=True,
                    ThrottleInterval=5, ProcessType="Interactive",
                    EnvironmentVariables={"HF_HUB_OFFLINE": "1", "TOKENIZERS_PARALLELISM": "false"}),
    "review": dict(ProgramArguments=[str(python), str(service / "storage.py"), "--review"],
                   WorkingDirectory=str(service), StartCalendarInterval={"Hour": 3, "Minute": 15},
                   ProcessType="Background"),
    "input": dict(ProgramArguments=[str(app / "Contents/MacOS/FlowType"), "--background"], RunAtLoad=True,
                  LimitLoadToSessionType="Aqua", ProcessType="Interactive"),
}


def launch(*args, check=True):
    return subprocess.run(["/bin/launchctl", *args], check=check, capture_output=not check)


def label(job):
    return "local.flowtype." + job


def plist(job):
    return agents / (label(job) + ".plist")


def stop(job):
    target = domain + "/" + label(job)
    if launch("print", target, check=False).returncode == 0:
        launch("bootout", target)
        for i in range(60):
            if launch("print", target, check=False).returncode != 0:
                return
            time.sleep(.1)


def install(job):
    data = jobs[job] | dict(Label=label(job), StandardErrorPath=str(logs / (job + ".log")),
                            StandardOutPath="/dev/null", Umask=0o077)
    plist(job).write_bytes(plistlib.dumps(data))
    launch("enable", domain + "/" + label(job))
    launch("bootstrap", domain, str(plist(job)))


def replace_app():
    app.parent.mkdir(parents=True, exist_ok=True)
    if app.exists():
        info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
        if info["CFBundleIdentifier"] != label("input"):
            raise RuntimeError("Another application is using the name FlowType")
    stage = support / "app-stage"
    subprocess.run(["ditto", str(project / ".build/FlowType.app"), str(stage)], check=True)
    subprocess.run(["codesign", "--verify", "--strict", str(stage)], check=True)
    old = support / "app-previous"
    if app.exists():
        app.rename(old)
    try:
        stage.rename(app)
    except Exception:
        if old.exists():
            old.rename(app)
        raise
    if old.exists():
        shutil.rmtree(old)


if __name__ == "__main__":
    for directory in (agents, service, logs):
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    selected = ["input"] if "--app-only" in sys.argv else list(jobs)
    for job in reversed(selected):
        stop(job)
    if "--unload" in sys.argv:
        for job in selected:
            plist(job).unlink(missing_ok=True)
        sys.exit(0)
    replace_app()
    if "service" in selected:
        for source in (project / "Service").glob("*.py"):
            shutil.copyfile(source, service / source.name)
        shutil.copyfile(project / "Scripts/local_model.py", service / "local_model.py")
        subprocess.run([python, service / "storage.py", "--review"], check=True)
    for job in selected:
        install(job)
        print(f"Installed {plist(job)}")
