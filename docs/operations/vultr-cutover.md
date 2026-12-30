# Vultr Radioless Hub Cutover

This is the operator runbook for blue/green replacement. Do not delete the old server during staging, cutover, or the rollback-retention period.

## Preconditions

- New host is Debian 13 amd64 with the reviewed framework commit checked out cleanly.
- Private inventory pins that exact commit.
- Provider backup and firewall are enabled.
- Raw legacy evidence and snapshots are outside Git.
- `production_services_enabled: false` is committed in private inventory.
- The legacy VM is retained for rollback, and its intended service state is explicitly recorded. Do not stop a working legacy node merely to stage its replacement. At an operator-approved legacy-stop gate, stop and persistently disable Asterisk; if it reappears or requires stronger retention protection, mask the unit and verify its link resolves to `/dev/null`, with no Asterisk process or identity listeners. A disabled legacy unit with `Restart=always` has previously reappeared. Never allow both old and new identity-bearing services to run.

## Stage

Run check mode first:

```bash
.venv/bin/ansible-playbook \
  -i ../allstar-node-inventory/inventory/hosts.yml \
  playbooks/vultr-hub.yml \
  --limit cloud-hub \
  --vault-id production@/home/jarvis/.config/allstar-node-factory/vault-production.key \
  --extra-vars @../allstar-node-inventory/topology/permanent-links.yml \
  --extra-vars @../allstar-node-inventory/vault/production.yml \
  --check --diff
```

Expected: no secret values, unexpected deletions, or preflight failures. Identity-bearing services remain inactive.

Apply the staged configuration by removing only `--check --diff` from that exact command. Expected: configuration, protected web tools, firewall, and backup exist while Asterisk registration, EchoLink login, and Broadcastify transmission remain inactive.

Initialize AllScan only through the protected management path. Create the first Superuser. Public Permission may be `None`, or `Read Only` only when `allscan_public_read_only_enabled: true` is explicitly declared and the deployment gate confirms at least one user plus effective permission `Read Only`. Expected: the database exists and AllScan validation changes from `INIT_REQUIRED` to `PASS`.

If `asl-web-ui` is enabled, first verify `sshd -T` and each operator/source `sshd -T -C` context report `authenticationmethods publickey`, `passwordauthentication no`, and `kbdinteractiveauthentication no`. Set the declared operator's local PAM password interactively with `sudo passwd <user>`; never pass it in chat, command arguments, inventory, or repository content. Open `https://<node>/asl-web-ui/` from an approved management CIDR and verify the operator can log in. From an unapproved source, the managed hostname, direct-IP host, and unknown/default hostname must each return HTTP `403` over HTTPS; HTTP may only redirect to that denied HTTPS endpoint. Review the node pages and raw-file editor without saving. The Web UI is not a second source of truth: use **Review and save** to inspect proposed changes, promote accepted durable values into private inventory and factory templates, and run factory check/apply after every Web UI, `asl-menu`, or manual edit. Verify `/var/lib/asl-web-ui/snapshots` and `/var/lib/asl-web-ui/audit.jsonl` exist after an exercised edit. Do not use the Web UI to restart Asterisk while `production_services_enabled: false`.

## Validate staging

```bash
.venv/bin/ansible-playbook \
  -i ../allstar-node-inventory/inventory/hosts.yml \
  playbooks/validate.yml \
  --limit cloud-hub \
  --vault-id production@/home/jarvis/.config/allstar-node-factory/vault-production.key \
  --extra-vars @../allstar-node-inventory/topology/permanent-links.yml \
  --extra-vars @../allstar-node-inventory/vault/production.yml
```

Expected: non-production checks are `PASS`; identity checks are `NOT_APPLICABLE`; AllScan is `PASS`.

## Controlled activation

1. Take a fresh snapshot and final backup of the old node. Expected: artifact identifiers and checksums are recorded privately.
2. Stop old Asterisk, EchoLink, and Broadcastify processes. Expected: the old node has no registration, EchoLink login, or feed connection.
3. Change only private inventory to `production_services_enabled: true`.
4. Run the deployment command:

```bash
.venv/bin/ansible-playbook \
  -i ../allstar-node-inventory/inventory/hosts.yml \
  playbooks/vultr-hub.yml \
  --limit cloud-hub \
  --vault-id production@/home/jarvis/.config/allstar-node-factory/vault-production.key \
  --extra-vars @../allstar-node-inventory/topology/permanent-links.yml \
  --extra-vars @../allstar-node-inventory/vault/production.yml
```

Expected: one HTTP registration and only the explicitly enabled integrations and topology links. EchoLink, Broadcastify, and permanent-link counts must match the private deployment record; a disabled feature is `NOT_APPLICABLE`, not a reason to enable it. An inbound permanent link initiated by a peer does not imply a local startup macro.

## Functional acceptance

Verify inbound and outbound AllStarLink connections, two-way audio, DTMF, telemetry, authenticated dashboard controls, and each enabled integration/link. Record EchoLink inbound/outbound behavior and Broadcastify presence/quality only when those features are enabled; verify anonymous AllScan remains read-only when public Read Only is approved. Expected: applicable items are recorded `PASS`, and disabled features `NOT_APPLICABLE`, in a redacted private report.

Run the reboot matrix in order: cloud-host cold reboot, Asterisk-only restart, bounded network interruption, DVSwitch-node reboot, audio/DTMF retest, and final backup. Expected: services and the permanent link recover after every applicable test. If the DVSwitch reboot cannot be performed, acceptance is incomplete.

## Rollback

If a material acceptance check fails:

1. Stop the new Asterisk, EchoLink, and Broadcastify identity-bearing services. Expected: the new node no longer registers or transmits.
2. Set `production_services_enabled: false` on the new inventory. Expected: the fail-safe state is recorded.
3. With replacement inactivity, process absence, and identity-listener absence verified, explicitly unmask the legacy unit if masked (`systemctl unmask asterisk`), then start the old server's Asterisk with `systemctl enable --now asterisk`. Expected: legacy registration and its actually configured integrations/links return; do not invent or enable absent feeds.
4. Re-run inbound/outbound audio and DTMF tests. Expected: legacy service is functional.
5. Preserve the new host for diagnosis; do not delete either server. Expected: both rollback paths remain available.
