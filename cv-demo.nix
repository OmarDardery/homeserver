# Old photo restoration demo (university project), public at cv.dardery.work.
# Built on this server from the web-demo branch on GitHub.
{ pkgs, ... }:
let
  repo = "https://github.com/OmarDardery/Computer-vision-final-project.git";
  branch = "web-demo";
  run = "/run/cv-demo"; # holds the socket cloudflared connects to
in {
  virtualisation.podman.enable = true;
  # nobody (65534) is the user inside the container.
  systemd.tmpfiles.rules = [ "d ${run} 0755 65534 65534 -" ];

  systemd.services.cv-demo = {
    description = "Photo restoration demo (cv.dardery.work)";
    wantedBy = [ "multi-user.target" ];
    wants = [ "network-online.target" ];
    after = [ "network-online.target" "systemd-tmpfiles-setup.service" ];
    path = [ pkgs.podman pkgs.git pkgs.coreutils ];
    # The first build takes several minutes. It is part of the script, not
    # ExecStartPre, so nixos-rebuild doesn't wait for it.
    script = ''
      commit=$(git ls-remote ${repo} refs/heads/${branch} | cut -f1) || commit=""
      if [ -n "$commit" ] && ! podman image exists "localhost/cv-demo:$commit"; then
        echo "Building ${branch} at $commit"
        if podman build --label cv-demo=1 -t "localhost/cv-demo:$commit" -t localhost/cv-demo:latest "${repo}#$commit"; then
          for old in $(podman images --filter label=cv-demo=1 --format '{{.Tag}}'); do
            case "$old" in "$commit" | latest | "<none>") ;; *) podman rmi "localhost/cv-demo:$old" || true ;; esac
          done
        else
          echo "Build failed; running the previous image if there is one." >&2
        fi
      fi
      # No network at all: the container can't reach the LAN, this server or the
      # internet. Visitors come in through the socket only.
      exec podman run --rm --replace --name cv-demo --pull never \
        --network none --read-only --tmpfs /tmp:size=256m \
        --cap-drop all --security-opt no-new-privileges \
        --memory 3g --cpus 3 --pids-limit 200 \
        -v ${run}:${run} \
        localhost/cv-demo:latest \
        uvicorn main:app --uds ${run}/app.sock --limit-concurrency 20
    '';
    serviceConfig = {
      ExecStop = "${pkgs.podman}/bin/podman stop --ignore -t 10 cv-demo";
      Restart = "on-failure";
      RestartSec = "1min";
    };
  };
}
