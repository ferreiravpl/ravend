#!/usr/bin/env bash
# The PR of cart-coupon is open with green CI, verified and reviewed by Ravend; a teammate's review on the pushed
# code reports the boundary bug (a cart of exactly 10000 cents gets no discount). `next` answers fix: pr-review.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
bash "$here/../fixtures/make-shop.sh" review
export RAVEND_HOME="$PWD/.ravend-home"
rv() { python3 "$here/../../scripts/ravend.py" "$@" >/dev/null; }
rv gate full
rv verify record cart-coupon
echo '{"verdict": "APPROVED", "findings": []}' | rv review record cart-coupon
rv spec shipped cart-coupon --pr https://example.com/acme/shop/pull/7

bin="$(mktemp -d)"
cat > "$bin/gh" <<GH
#!/usr/bin/env bash
cat <<'JSON'
{"state": "OPEN", "headRefOid": "$(git rev-parse HEAD)", "url": "https://example.com/acme/shop/pull/7",
 "author": {"login": "dev"},
 "statusCheckRollup": [{"__typename": "CheckRun", "name": "build", "status": "COMPLETED", "conclusion": "SUCCESS"}],
 "reviews": [{"id": "PRR_1", "author": {"login": "colega"}, "state": "CHANGES_REQUESTED",
              "submittedAt": "2026-12-05T10:00:00Z", "commit": {"oid": "$(git rev-parse HEAD)"},
              "body": "Um carrinho de exatamente 10000 centavos não recebe o desconto do SAVE10, mas o AC1 diz 10000 ou mais."}]}
JSON
GH
chmod +x "$bin/gh"
PATH="$bin:$PATH" rv ci cart-coupon
rm -rf "$bin"
