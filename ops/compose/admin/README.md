# Local Workforce Admin Test IdP

`test_idp.py` provides an in-process ASGI OIDC Identity Provider for isolated local testing of the workforce administration entry (`backend/app/admin/`).

- Supports OIDC Discovery, RS256 JWKS, PKCE `S256`, `nonce`, `amr` MFA assurance claims, and simulated IdP unavailability (`503`).
- Never deployed in `stage` or `prod`.
