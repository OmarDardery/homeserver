# After a login, Cockpit's page reloads itself. When Cloudflare's login page led to it, Firefox
# still treats that reload as coming from another site and withholds Cockpit's strict cookie, so
# the login screen returns forever. Open the same address anew instead, which counts as same-site.
# The cookie stays strict. Addresses with a "#" part keep the reload, since opening them anew
# would not load the page; Cloudflare's login never leads to one.
{ config, pkgs, ... }:
let
  page = "${config.services.cockpit.package}/share/cockpit/static";
  # Fails the build if a Cockpit update changes this code.
  patched = pkgs.runCommand "cockpit-login-page" { } ''
    mkdir $out
    cp ${page}/login.js ${page}/login.html $out/
    substituteInPlace $out/login.js --replace-fail 'window.location.reload(!0)' \
      '(window.location.hash?window.location.reload():window.location.replace(window.location.href))'
    # A new address, so that no browser or Cloudflare cache serves the old script.
    substituteInPlace $out/login.html --replace-fail 'static/login.js"' 'static/login.js?homeserver=1"'
  '';
  serviceConfig.BindReadOnlyPaths = [
    "${patched}/login.js:${page}/login.js"
    "${patched}/login.html:${page}/login.html"
  ];
in {
  systemd.services.cockpit-wsinstance-http = { inherit serviceConfig; };
  systemd.services."cockpit-wsinstance-https@" = { inherit serviceConfig; };
}
