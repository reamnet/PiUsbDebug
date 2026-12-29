# PiUsbDebug v3.0.11 dashboard upgrade

## Normal installation on v3.0.10

Wait until the maintainer publishes **v3.0.11** as the latest stable release. A candidate branch or a prerelease is insufficient. Start with one Pi and check its operation before updating the others.

1. Use the existing managed dashboard on an isolated network. Export any captures you need, pause automation and release controls. Keep another pointing device available while USB reconnects. Leave power and networking connected.
2. In **Software updates** select **Check for updates**. Verify the installed version is v3.0.10 and the offer says **Install v3.0.11**. Select it once. The Pi needs GitHub API and Git HTTPS access, working DNS, free storage and a clean, fast-forwardable main checkout.
3. Leave the dashboard visible. The bridge continues running during download. USB disconnects briefly for shutdown, the Git update and the systemd restart. The standard restart delay is five seconds plus startup time. If the tab was closed, reopen the same URL. Refresh a stale tab.
4. Check the installed version, login with the existing password in a fresh browser, receiver, mappings, profiles, presets, lifetime totals and actual mouse operation. Check for updates again. There should be no second offer of the same release. See the [physical checks](PI-3.0.11-TEST.md#acceptance-checklist).

No shell, branch change, installer, package installation, manual migration or reboot is needed on a healthy managed v3.0.10 installation. The timed diagnostic service and a manually run bridge do not provide this update path.

## Compatibility and recovery boundaries

The installed v3.0.10 code owns the entire first update. It reads `pi_bridge/VERSION`, uses the fixed repository's public `/releases/latest` endpoint, requires a newer numeric `vMAJOR.MINOR.PATCH` stable release and rechecks that release under the install lock. It fetches the exact tag and main atomically into private refs. The tag's source version must match. The current commit must be an ancestor of the tag, which must be on upstream main. After orderly bridge exit it rechecks clean main and the original revision and applies only a fast-forward. It records the result in `settings.release-update.json`. The existing root service restarts through `Restart=always`. The installed message confirms the Git update. A responding dashboard and working input are separate acceptance checks.

The upgrade never runs `install-pi.sh`. Service arguments, overrides, boot overlays and USB setup stay in place. Existing receiver selection, native settings, saved profiles, presets, portable library, history and `web-password` remain outside the checkout. Normal shutdown can checkpoint counters. Live captures and transient automation state are in memory. New settings load in memory, with no migration write or partial conversion to recover. A missing toggle button means disabled, with defaults of three presses within 600 ms. A missing or invalid access policy requires network authentication. Only an explicit saved opt-out enables password-free access. Existing local-only loopback behavior continues. A later settings save uses atomic file replacement.

**Keep authentication on.** On an explicitly password-free dashboard any reachable client can change mappings, inspect captures and request a validated update that disconnects USB. Limit HTTP access to trusted operators. The release URL, tag rules, ancestry and clean-tree checks still apply.

| Observation | Action |
| --- | --- |
| No offer | Confirm the published latest version, managed service, network and GitHub availability. Manual check bypasses the six-hour success cache. |
| Download or validation failure | The running checkout normally remains active. Resolve connectivity or release metadata and check again. Concurrent install requests are rejected. |
| Dirty, detached or divergent checkout | Preserve local work. Have the operator inspect the checkout. Never reset, force a merge or disable validation to accept a release. The detached test procedure below is specific to known testers. |
| Power loss after fetch and before apply | Once service resumes, check the installed version and retry if still on v3.0.10 with a clean checkout. |
| Disk full, power loss during Git writes, or persistent boot failure | Stop fleet rollout. Local intervention may be required. Inspect free space, service logs, Git status, HEAD and settings before retrying. Preserve the configuration directory privately. An interrupted worktree update is not transactional. A malformed file needs repair or restoration from a known compatible copy. |
| Need a downgrade | There is no dashboard downgrade. The [rollback helper](PI-3.0.11-TEST.md#roll-back-offline-to-v3010) is for a detached test with main still on v3.0.10. Do not point v3.0.10 at settings saved by v3.0.11 without removing the three new toggle fields from active and nested native profiles. |

### Updates started on v3.0.11 and later

The original v3.0.10 updater has no automatic snapshot or disk reserve. For subsequent installations v3.0.11 checks an 8 MiB free-space margin before and after fetch, plus room for the backup on the configuration filesystem. This cannot predict the full Git space requirement. After shutdown it streams a single uncompressed, mode 0600 `/root/.config/hwac-pi/settings.pre-update.zip` through an atomic replacement and retains the old Git revision at `refs/piusbdebug/update/previous`. Backup failure blocks the merge. The last attempted apply replaces the snapshot. Keep it private, including after a password change. It contains the previous credential, policy if present, settings, native profiles, portable library, history and a revision manifest. It excludes unrelated files, service units and boot configuration. It must never be uploaded or served by the dashboard.

Neither version automatically resets a failed checkout or rolls back to an older parser. The restarting service cannot supervise its own startup failure. Systemd retries, and the dashboard polls for reconnection. Persistent failures require operator diagnosis. A previous revision and snapshot are recovery aids, not a health guarantee.

## Detached test installations only

An earlier detached candidate already identifies itself as v3.0.11. It cannot update to the same version from the dashboard. After stable publication, use this **one-time operator procedure** on the standard managed layout. Use the published full commit ID from the maintainer. Save captures, pause automation, release controls and close dashboard tabs. Use a trusted console or SSH. The helper from the pinned published commit also works when the earlier helper lacks this action.

```bash
read -r -p 'Published v3.0.11 commit: ' stable
sudo bash -euo pipefail -c '
  cd /root/PiUsbDebug
  [[ "$1" =~ ^[0-9a-f]{40}$ ]]
  git fetch --atomic --no-tags https://github.com/reamnet/PiUsbDebug.git \
    +refs/tags/v3.0.11:refs/piusbdebug/update/release \
    +refs/heads/main:refs/piusbdebug/update/main
  test "$(git rev-parse refs/piusbdebug/update/release^{commit})" = "$1"
  git merge-base --is-ancestor "$1" refs/piusbdebug/update/main
  git show "$1:scripts/pi_candidate.py" | /usr/bin/python3 -B - return-to-main "$1"
  test "$(git branch --show-current)" = main
  test "$(git rev-parse HEAD)" = "$1"
  git status --short --branch
  systemctl is-active hwac-native.service
' bash "$stable"
```

The helper checks the managed layout, clean detached ancestry, tag, upstream main and saved local main. It locks installation, stops the service, makes a private copy under `/root/piusbdebug-before-return-to-main-*`, fast-forwards the unused main branch locally, switches to it and starts the service. It preserves even the test gesture and any explicit password-free policy. Check sign-in and restore authentication on shared networks. Check the dashboard and USB after startup. A stale origin tracking ref may show main ahead. Do not push from the Pi. If validation fails, preserve the checkout for review. Future newer stable tags can use the dashboard.

## Maintainer publication checklist

**Requires separate approval for integration and publication.** First qualify on a Pi 4 with the [candidate guide](PI-3.0.11-TEST.md). Check the final branch SHA, successful CI, WSL tests and the absence of a conflicting release. The following commands assume unchanged main at v3.0.10 and a clean local repository. Stop on any mismatch and requalify any changed history. Preserve candidate ancestry for detached testers.

```bash
set -euo pipefail
repo=reamnet/PiUsbDebug
read -r -p 'Qualified candidate commit: ' sha
[[ "$sha" =~ ^[0-9a-f]{40}$ ]]
test -z "$(git status --porcelain)"
git fetch origin main local/v3.0.11
test "$(git rev-parse origin/local/v3.0.11)" = "$sha"
test "$(git rev-parse origin/main)" = a7ac9ea78f0a66ec4ffe282d65b2f4237bf59007
test "$(git rev-parse main)" = "$(git rev-parse origin/main)"
git merge-base --is-ancestor origin/main "$sha"
test "$(git show "$sha:pi_bridge/VERSION")" = v3.0.11
test "$(gh api repos/$repo/releases/latest --jq .tag_name)" = v3.0.10
existing_tag=$(git ls-remote origin refs/tags/v3.0.11)
test -z "$existing_tag"
git switch main
git merge --ff-only "$sha"
git -c push.followTags=false push origin refs/heads/main:refs/heads/main
test "$(gh api repos/$repo/git/ref/heads/main --jq .object.sha)" = "$sha"
```

Wait for the main push workflow to pass. With publication approval in the same shell, publish the reviewed changelog section. GitHub creates the tag on the exact commit. No binary asset is required.

```bash
test "$(gh api repos/$repo/git/ref/heads/main --jq .object.sha)" = "$sha"
existing_tag=$(git ls-remote origin refs/tags/v3.0.11)
test -z "$existing_tag"
sed -n '/^## PiUsbDebug v3\.0\.11/,/^## PiUsbDebug v3\.0\.10/{ /^##/!p; }' CHANGELOG.md |
  gh release create v3.0.11 --repo "$repo" --target "$sha" --latest \
    --title 'PiUsbDebug v3.0.11' --notes-file -
test "$(gh api repos/$repo/releases/latest --jq 'select(.draft == false and .prerelease == false) | .tag_name')" = v3.0.11
git fetch --no-tags origin refs/tags/v3.0.11
test "$(git rev-parse FETCH_HEAD^{commit})" = "$sha"
```

Verify the actual public discovery and upgrade on one managed v3.0.10 Pi through the dashboard before proceeding to other installations. Record the release SHA, restart, authentication, settings, counters, USB enumeration and input results. A live stable release is visible to every eligible installation as soon as GitHub serves it as latest.
