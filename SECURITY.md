# Security

Please report a vulnerability through
[GitHub's private reporting](https://github.com/Marc-Dvci/readback/security/advisories/new), not in a public issue.
The supported version is the `main` branch.

Readback runs code that a model writes, on files a user uploads. The reports that matter most are anything that lets
a reader or an analysis script:

- open, write or list files, use the network, or start a process from inside the sandbox;
- read the server's API key or environment;
- get a result marked verified without reproducing every value the user gave.
