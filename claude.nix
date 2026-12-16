{ pkgs, ... }:
let
  dir = "/etc/homeserver/claude";
  compose = "${pkgs.podman-compose}/bin/podman-compose --project-name claude --file ${dir}/compose.yaml";
in {
  # Claude Code in Remote Control server mode, running 24/7 in its own
  # container (claude/). Drive it from the Claude app or claude.ai/code.
  environment.etc = {
    "homeserver/claude/compose.yaml".source = ./claude/compose.yaml;
    "homeserver/claude/Dockerfile".source = ./claude/Dockerfile;
    "homeserver/claude/entrypoint.sh".source = ./claude/entrypoint.sh;
  };
  systemd.services.claude-stack = {
    description = "Claude Code Remote Control (Compose stack)";
    wantedBy = [ "multi-user.target" ];
    wants = [ "network-online.target" ];
    after = [ "network-online.target" ];
    restartTriggers = [ ./claude/compose.yaml ./claude/Dockerfile ./claude/entrypoint.sh ];
    path = [ pkgs.podman pkgs.podman-compose ];
    serviceConfig = {
      Type = "oneshot";
      RemainAfterExit = true;
      # Builds the image on first start and whenever the files above change.
      ExecStart = "${compose} up -d --build --force-recreate";
      ExecStop = "${compose} down";
      TimeoutStartSec = "20min";
      TimeoutStopSec = "2min";
    };
  };
}
