# Security Policy

## Vulnerability Reporting

If you discover a security vulnerability in this project, please report it responsibly:

- **Email**: security@nvidia.com (for NVIDIA-related vulnerabilities)
- **GitHub Security Advisories**: Use the "Report a vulnerability" tab in this repository's Security section
- **Do not** create public issues for security vulnerabilities

We aim to respond to vulnerability reports within 48 hours.

---

## Secret Rotation Policy

### NVIDIA API Key Rotation Procedure

When NVIDIA API keys are compromised or need rotation, follow these steps immediately:

1. **Go to NVIDIA NGC/API Dashboard**
   - Navigate to [NVIDIA NGC](https://ngc.nvidia.com/) or the NVIDIA API dashboard
   - Sign in with your NVIDIA account

2. **Revoke Compromised Keys**
   - Locate the compromised API keys in your account settings
   - Revoke/delete each compromised key immediately

3. **Generate New Keys**
   - Create new API keys with appropriate scopes/permissions
   - Copy the new keys securely (they won't be shown again)

4. **Update CI/CD Secrets**
   - Update GitHub Actions secrets: Go to Repository Settings → Secrets and variables → Actions
   - Update any other CI/CD systems (GitLab CI, Jenkins, etc.)
   - Update any deployment environment variables

5. **Verify New Keys Work**
   - Test the new keys with a simple API call
   - Run any integration tests that use NVIDIA APIs
   - Confirm all automated workflows pass

6. **Update Team/Password Manager**
   - Share new keys securely with authorized team members
   - Update password manager entries (1Password, Bitwarden, etc.)
   - Remove old keys from all shared resources

### Rotation Timeline

- **Immediate (within 1 hour)**: Revoke compromised keys, generate replacements
- **Within 4 hours**: Update all CI/CD systems and verify
- **Within 24 hours**: Complete team notification and password manager updates
- **Within 72 hours**: Post-rotation audit complete

---

## Current Incident Status

### Compromised Keys Summary

**5 NVIDIA API keys compromised** as of commit `07a8fc7` (2026-12-03 ~01:19 +0700):

| # | Location | Key Identifier |
|---|----------|----------------|
| 1 | `nvidia-nim-model.json:test_results_summary.auth_key` | Embedded in JSON test results |
| 2-5 | `.env` file (4 keys referenced) | Environment variable references |

### Exposure Timeline

- **Exposed since**: Commit `07a8fc7` (2026-12-03 ~01:19 +0700)
- **Public duration**: ~44+ minutes before security audit detection
- **Raw file accessible**: `https://raw.githubusercontent.com/lokah1945/model_fetcher/main/nvidia-nim-model.json`

### Detection Status

- **GitHub Secret Scanning**: 0 alerts (pattern not covered by default rules)
- **Manual audit**: Detected during repository security review

### Required Immediate Action

> **⚠️ ACTION REQUIRED**: Rotate all 5 keys at NVIDIA dashboard NOW

---

## Rotation Procedure (Detailed)

### Step-by-Step Execution

```bash
# 1. Verify current keys are revoked (after dashboard rotation)
# Test that old keys no longer work
curl -H "Authorization: Bearer OLD_KEY" https://api.nvidia.com/v1/models
# Should return 401 Unauthorized

# 2. Test new keys
export NVIDIA_API_KEY="NEW_KEY_FROM_DASHBOARD"
curl -H "Authorization: Bearer $NVIDIA_API_KEY" https://api.nvidia.com/v1/models
# Should return 200 OK with model list

# 3. Update GitHub Actions secrets (via CLI or UI)
gh secret set NVIDIA_API_KEY --body "NEW_KEY" --repo lokah1945/model_fetcher

# 4. Run verification tests
python -m pytest tests/ -v -k "nvidia"
```

### Verification Checklist

- [ ] All 5 old keys revoked at NVIDIA dashboard
- [ ] 5 new keys generated and stored securely
- [ ] GitHub Actions secrets updated
- [ ] Local `.env` files updated (and re-added to `.gitignore`)
- [ ] CI/CD pipelines passing with new keys
- [ ] Team members notified and password manager updated
- [ ] Old keys removed from all documentation/examples

---

## Post-Rotation Actions

### Audit NVIDIA Usage & Billing

1. **Check NVIDIA NGC billing/usage dashboard** for anomalous activity
2. **Review API call logs** for unauthorized usage during exposure window (~44 minutes)
3. **Monitor for 30 days** for any delayed abuse

### Check GitHub Audit Log

1. Go to Repository → Settings → Security → Audit log
2. Filter for:
   - Secret scanning alerts (if any retroactively triggered)
   - Access to the compromised files via raw URLs
   - Any unusual clone/fork activity during exposure window

### Document Lessons Learned

- Update this SECURITY.md with incident timeline
- Add any new patterns to secret scanning configuration
- Brief team on incident and prevention measures

---

## Prevention Measures

### Implemented (Task 0.2)

- **`.gitignore`**: Added patterns for `.env`, `*.json` with secrets, `*secret*`, `*key*`
- **Secret Scanning**: Enabled GitHub secret scanning + custom patterns for NVIDIA keys
- **Pre-commit Hooks**: Installed `detect-secrets` and `gitleaks` via pre-commit framework

### Ongoing Practices

1. **Never commit secrets** - Use environment variables and secret managers
2. **Rotate keys quarterly** - Scheduled rotation reduces blast radius
3. **Use short-lived tokens** - Prefer OAuth/JWT over static API keys where possible
4. **Monitor secret scanning alerts** - Treat every alert as real until proven otherwise
5. **Regular security audits** - Quarterly review of repository security posture

### Emergency Contacts

| Role | Contact |
|------|---------|
| Security Team | security@nvidia.com |
| Repository Admin | GitHub @lokah1945 |
| NVIDIA Support | NGC Support Portal |

---

## References

- [GitHub Security Advisories Documentation](https://docs.github.com/en/code-security/security-advisories)
- [NVIDIA NGC API Key Management](https://ngc.nvidia.com/setup/api-key)
- [GitHub Secret Scanning](https://docs.github.com/en/code-security/secret-scanning)
- [pre-commit hooks for secrets](https://pre-commit.com/hooks.html)
- [detect-secrets](https://github.com/Yelp/detect-secrets)
- [gitleaks](https://github.com/gitleaks/gitleaks)

---

*Last updated: 2026-12-03 | Incident: 5 NVIDIA API keys compromised in commit 07a8fc7*