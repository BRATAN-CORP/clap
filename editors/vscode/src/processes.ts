import * as cp from "child_process";

export function terminateProcessTree(child: cp.ChildProcess): void {
  const pid = child.pid;
  if (!pid) {
    return;
  }

  if (process.platform === "win32") {
    const killer = cp.spawn("taskkill", ["/pid", String(pid), "/t", "/f"], {
      stdio: "ignore",
      windowsHide: true,
    });
    killer.unref();
    return;
  }

  let signalledGroup = false;
  try {
    process.kill(-pid, "SIGTERM");
    signalledGroup = true;
  } catch {
    try {
      process.kill(pid, "SIGTERM");
    } catch {
      return;
    }
  }

  const killer = setTimeout(() => {
    if (signalledGroup) {
      try {
        process.kill(-pid, "SIGKILL");
        return;
      } catch {
        // Fall through to the direct child kill below.
      }
    }
    try {
      process.kill(pid, "SIGKILL");
    } catch {
      // The process already exited.
    }
  }, 1000);
  killer.unref();
}
