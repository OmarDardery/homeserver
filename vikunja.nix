{ ... }:
{
  # Vikunja task manager, native NixOS service (SQLite, DynamicUser state in
  # /var/lib/vikunja). Web UI and API listen on loopback only; nginx serves the
  # LAN name and the Cloudflare tunnel serves the public name behind Access.
  services.vikunja = {
    enable = true;
    address = "127.0.0.1";
    port = 3456;
    frontendScheme = "https";
    frontendHostname = "tasks.dardery.work";
    # Rendered by the Cockpit Secrets helper (VIKUNJA_* variables).
    environmentFiles = [ "/run/homeserver-secrets/vikunja.env" ];
    settings = {
      service = {
        timezone = "Africa/Cairo";
        # Create accounts with the CLI (see README), not the open sign-up form.
        enableregistration = false;
      };
      defaultsettings.timezone = "Africa/Cairo";
    };
  };
  systemd.services.vikunja = {
    after = [ "homeserver-secrets-materialize.service" ];
    requires = [ "homeserver-secrets-materialize.service" ];
  };
  # Let nginx pick up the MCP token include on boot.
  systemd.services.nginx = {
    after = [ "homeserver-secrets-materialize.service" ];
    wants = [ "homeserver-secrets-materialize.service" ];
  };

  services.nginx.virtualHosts = {
    "tasks.home.arpa".locations."/" = {
      proxyPass = "http://127.0.0.1:3456";
      proxyWebsockets = true;
      recommendedProxySettings = true;
      extraConfig = "client_max_body_size 64M;";
    };
    # Vikunja's built-in MCP server (Streamable HTTP at /api/v2/mcp) for Claude.
    # Claude connectors sign in with OAuth, which Vikunja does not offer, so
    # Cloudflare Access (Managed OAuth) authenticates the owner at the tunnel
    # and this loopback-only proxy adds the Vikunja API token. Nothing else of
    # Vikunja is reachable through this listener.
    vikunja-mcp = {
      listen = [ { addr = "127.0.0.1"; port = 8091; } ];
      locations."= /api/v2/mcp" = {
        proxyPass = "http://127.0.0.1:3456";
        recommendedProxySettings = true;
        extraConfig = ''
          set $vikunja_mcp_auth "";
          # Written by the Secrets helper only when VIKUNJA_API_TOKEN is set; a
          # glob that matches nothing is not an error.
          include /run/homeserver-nginx/vikunja-mcp-auth*.conf;
          # Replace whatever the client sent; empty sends no header (401).
          proxy_set_header Authorization $vikunja_mcp_auth;
          proxy_buffering off;
          proxy_read_timeout 1h;
        '';
      };
      locations."/".return = "404";
    };
  };
}
