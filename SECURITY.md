# Security

This repository implements a local single-operator workspace for synthetic data. The browser and API share a loopback origin. Production authentication and authorization are outside the current scope.

Report a suspected issue privately to the repository owner. Include the affected commit, the observed behavior and a minimal synthetic example. Keep credentials and internal incident data out of reports.

Evidence and agent outputs are untrusted data. The browser displays original evidence as text. The mock worker reads a captured incident snapshot through a narrow tool allowlist. It can write run results and tool events, while lifecycle changes go through the operator API.
