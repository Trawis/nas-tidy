# Security

Please report problems privately: **Security → Report a vulnerability** on this page, with the version and the steps. No real file names, passwords or keys.

Only the newest version gets fixes.

## Updates

The address is fixed in the program, and size, SHA-256, format and version of the download must fit. The SHA-256 comes from the same GitHub release, so it protects against damaged and mixed-up files, not against someone who can change the releases. The programs are not signed.

## Where a download comes from

Programs and the Docker image have a proof that they were built from this repository. Check it with the [GitHub CLI](https://cli.github.com):

```bash
gh attestation verify nas-tidy-linux -R Trawis/nas-tidy
```

```bash
gh attestation verify oci://ghcr.io/trawis/nas-tidy:latest -R Trawis/nas-tidy
```

## Login

After 10 wrong passwords from one address the wait grows from 1 to 15 minutes, for codes from 15 to 60. Prefer a long password, or add two-factor authentication. NAS Tidy has no https of its own: use it in your own network, over a VPN, or behind a proxy with https.
