// Expo config plugin: what the app trusts when it talks to its servers
// (docs/05_security.md).
//
// Android: network_security_config.xml pins the servers' certificate chains
//   to the given CA keys (until pinExpiration) and allows plain HTTP only to
//   http:// servers in the list (development). User-installed CAs are not
//   trusted (Android's default since 7, restated).
// iOS: NSPinnedDomains pins the same CA keys (iOS 14 and later); arbitrary
//   plain HTTP stays off, http:// servers in the list get an exception.
// HarmonyOS: network_config.json trusts no user-installed CA and allows plain
//   HTTP only to http:// servers in the list. HarmonyOS pins only the
//   server's own key, which Caddy changes at every renewal, so it gets no
//   pin-set (an app would stop working every two months).
//
// Only https:// servers on a name (not an address) are pinned.
const fs = require("fs");
const path = require("path");
const { withAndroidManifest, withDangerousMod, withInfoPlist } = require("expo/config-plugins");

function hosts(servers) {
  const parsed = servers.map((url) => new URL(url));
  const isName = (host) => !/^[\d.]+$/.test(host) && !host.includes(":");
  return {
    pinned: [...new Set(parsed.filter((u) => u.protocol === "https:" && isName(u.hostname)).map((u) => u.hostname))],
    plain: [...new Set(parsed.filter((u) => u.protocol === "http:").map((u) => u.hostname))],
  };
}

function escapeXml(text) {
  return String(text).replace(/[<>&"]/g, (c) => ({ "<": "&lt;", ">": "&gt;", "&": "&amp;", '"': "&quot;" }[c]));
}

function androidXml({ pinned, plain }, pins, expiration) {
  const lines = [
    '<?xml version="1.0" encoding="utf-8"?>',
    "<network-security-config>",
    '  <base-config cleartextTrafficPermitted="false">',
    '    <trust-anchors><certificates src="system" /></trust-anchors>',
    "  </base-config>",
  ];
  if (pinned.length && pins.length) {
    lines.push('  <domain-config cleartextTrafficPermitted="false">');
    for (const host of pinned) {
      lines.push(`    <domain includeSubdomains="false">${escapeXml(host)}</domain>`);
    }
    lines.push(`    <pin-set expiration="${escapeXml(expiration)}">`);
    for (const pin of pins) {
      lines.push(`      <pin digest="SHA-256">${escapeXml(pin)}</pin>`);
    }
    lines.push("    </pin-set>", "  </domain-config>");
  }
  if (plain.length) {
    lines.push('  <domain-config cleartextTrafficPermitted="true">');
    for (const host of plain) {
      lines.push(`    <domain includeSubdomains="false">${escapeXml(host)}</domain>`);
    }
    lines.push("  </domain-config>");
  }
  lines.push("</network-security-config>", "");
  return lines.join("\n");
}

function withAndroid(config, sets, pins, expiration) {
  config = withDangerousMod(config, ["android", async (mod) => {
    const dir = path.join(mod.modRequest.platformProjectRoot, "app", "src", "main", "res", "xml");
    fs.mkdirSync(dir, { recursive: true });
    fs.writeFileSync(path.join(dir, "network_security_config.xml"), androidXml(sets, pins, expiration));
    return mod;
  }]);
  return withAndroidManifest(config, (mod) => {
    const application = mod.modResults.manifest.application[0];
    application.$["android:networkSecurityConfig"] = "@xml/network_security_config";
    delete application.$["android:usesCleartextTraffic"];
    return mod;
  });
}

function withIos(config, { pinned, plain }, pins) {
  return withInfoPlist(config, (mod) => {
    const ats = { NSAllowsArbitraryLoads: false };
    if (pinned.length && pins.length) {
      ats.NSPinnedDomains = Object.fromEntries(pinned.map((host) => [host, {
        NSIncludesSubdomains: false,
        NSPinnedCAIdentities: pins.map((pin) => ({ "SPKI-SHA256-BASE64": pin })),
      }]));
    }
    if (plain.length) {
      ats.NSExceptionDomains = Object.fromEntries(plain.map((host) => [host, {
        NSExceptionAllowsInsecureHTTPLoads: true, NSIncludesSubdomains: false,
      }]));
    }
    mod.modResults.NSAppTransportSecurity = ats;
    return mod;
  });
}

function withHarmony(config, { plain }) {
  let plugins;
  try {
    plugins = require("@expo-harmony/config-plugins");
  } catch {
    return config;
  }
  // Network Kit and Remote Communication Kit read this profile by its name;
  // module.json5 has no field for it (API 24's schema refuses one).
  return plugins.withHarmonyJsonFile(config, {
    path: "entry/src/main/resources/base/profile/network_config.json",
    owner: "followapp/network-security",
    action: (mod) => {
      const security = { "base-config": { cleartextTrafficPermitted: false } };
      if (plain.length) {
        security["domain-config"] = [{
          domains: plain.map((name) => ({ name, "include-subdomains": false })),
          cleartextTrafficPermitted: true,
        }];
      }
      mod.modResults["network-security-config"] = security;
      mod.modResults["trust-global-user-ca"] = false;
      mod.modResults["trust-current-user-ca"] = false;
      return mod;
    },
  });
}

module.exports = function withNetworkSecurity(config, { servers = [], pins = [], pinExpiration = "2028-12-31" } = {}) {
  const sets = hosts(servers);
  config = withAndroid(config, sets, pins, pinExpiration);
  config = withIos(config, sets, pins);
  return withHarmony(config, sets);
};

module.exports.androidXml = androidXml;
module.exports.hosts = hosts;
