# Headscale snap

This repository provides a strictly confined snap package for [Headscale](https://github.com/juanfont/headscale).

For user documentation, please see the listing for [Headscale on the Snap Store](https://snapcraft.io/headscale),
and reference [docs/](./docs/) in this repo.

## Local development

You can build the snap locally with:

```
snapcraft --use-lxd
```

The locally built snap must be installed in dangerous mode (because there are no signatures from the Snap Store):

```
sudo snap install --dangerous headscale_*.snap
```


## End-to-end tests

Each pull request to `main` builds this snap and tests it with the `tailscale` and `derper` snaps
from `latest/edge`, on amd64 and arm64. Pull requests that only change `.md` or `.rst` files are skipped.

The tests are in [tailscale-headscale-derper-test](https://github.com/canonical/tailscale-headscale-derper-test),
shared by the three snaps. [e2e workflow](.github/workflows/e2e.yaml) sets which version of them runs here.

- [Run the tests locally](https://github.com/canonical/tailscale-headscale-derper-test/blob/main/docs/local-e2e-testing.md)
- [Change this snap and the tests together](https://github.com/canonical/tailscale-headscale-derper-test#change-a-snap-and-the-suite-together)

## License

This packaging repository is released under the BSD 3-Clause "New" or "Revised" license.

Headscale is released under the BSD 3-Clause "New" or "Revised" license.
Please see the upstream repository for more information: https://github.com/juanfont/headscale

The logo in docs/logo.png is a resized copy of [`headscale3-dots.png` from the upstream Headscale repository](https://github.com/juanfont/headscale/blob/main/docs/logo/headscale3-dots.png).
