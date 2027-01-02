"""The words by which npm, pnpm, yarn and bun tell an install from anything else."""
INSTALLS = {"npm": {"install", "i", "in", "ins", "inst", "insta", "instal", "isnt", "isnta", "isntal", "isntall", "add", "ci", "clean-install", "ic",
                    "install-clean", "isntall-clean", "install-test", "it", "cit", "clean-install-test", "sit", "update", "up", "upgrade", "udpate"},
            "pnpm": {"install", "i", "add", "update", "up", "upgrade", "install-test", "it"},
            "yarn": {"install", "add", "up", "upgrade"}, "bun": {"install", "i", "add", "a", "update"}}
# commands that install nothing; any other word behind an unknown option is that option's value
OTHER_COMMANDS = set("""run run-script build test t exec x start stop restart dlx create init view info show v ls ll la list outdated audit explain why
    pack publish version config c get set cache doctor ping search s find fund login logout adduser whoami token owner author team access dist-tag
    dist-tags deprecate undeprecate unpublish link ln unlink uninstall un remove rm r prune dedupe ddp rebuild rb root prefix bin docs home repo bugs
    issues star stars unstar completion help edit explore diff query pkg sbom hook org profile shrinkwrap setup store env node workspace workspaces
    licenses import fetch patch patch-commit deploy server self-update approve-builds pm outdated upgrade-interactive""".split())
PACKAGE_VALUED = {"--registry", "--cache", "--userconfig", "--globalconfig", "--loglevel", "--workspace", "-w", "--omit", "--include", "--tag", "--otp",
                  "--script-shell", "--store-dir", "--virtual-store-dir", "--network-concurrency", "--network-timeout", "--reporter", "--modules-folder",
                  "--cache-folder", "--config", "-c", "--use-yarnrc", "--mutex", "--backend", "--cache-dir", "--install-strategy", "--before",
                  *(f"--{name}" for name in """access audit-level auth-type ca cafile call cert cidr cpu depth editor fetch-retries fetch-retry-factor
                    fetch-retry-maxtimeout fetch-retry-mintimeout fetch-timeout git heading https-proxy key libc local-address location lockfile-version
                    logs-dir logs-max maxsockets message min-release-age node-options noproxy os pack-destination package prefix preid proxy
                    replace-registry-host scope script-shell shell state-dir tag-version-prefix umask user-agent viewer which""".split())}
PACKAGE_MANAGERS = {"npm", "pnpm", "yarn", "bun"}
CACHE_CLEANS = {("uv", "cache", "clean"), ("uv", "cache", "prune"), ("pnpm", "store", "prune"), ("npm", "cache", "clean"), ("npm", "cache", "rm"),
                ("yarn", "cache", "clean"), ("bun", "pm", "cache"), ("pip", "cache", "purge"), ("pip3", "cache", "purge"), ("go", "clean", "-cache"),
                ("go", "clean", "-modcache")}
STORES = {"npm": ".npm", "pnpm": ".local/share/pnpm", "yarn": ".cache/yarn", "bun": ".bun", "uv": ".cache/uv", "pip": ".cache/pip", "pip3": ".cache/pip"}
BUILDERS = PACKAGE_MANAGERS | {"cargo", "uv", "pip", "pip3", "npx", "next", "vite", "virtualenv"}
