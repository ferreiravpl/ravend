#!/usr/bin/env bash
# shop + ../billing of the same organization, which reads the file shop writes. No profile relates the two.
set -euo pipefail
bash "$(dirname "$0")/make-shop.sh" base
cat > src/receipt.js <<'JS'
/** One line of the nightly receipts file. */
export function receiptLine(order) {
  return [order.id, order.totalCents, order.coupon ?? ''].join(';');
}
JS
cat > test/receipt.test.js <<'JS'
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { receiptLine } from '../src/receipt.js';
test('receipt line', () => assert.equal(receiptLine({ id: 'o1', totalCents: 900, coupon: 'SAVE10' }), 'o1;900;SAVE10'));
JS
git add -A && git commit -qm "receipts file"
B=../billing; rm -rf $B; mkdir -p $B/src
echo '{ "name": "billing", "private": true, "type": "module" }' > $B/package.json
cat > $B/src/import.js <<'JS'
/** Reads the shop's nightly receipts file into invoices. */
export function invoices(file) {
  return file.split('\n').filter(Boolean).map((line) => {
    const [orderId, amountCents, coupon] = line.split(';');
    return { orderId, amountCents: Number(amountCents), discounted: coupon !== '' };
  });
}
JS
( cd $B && git init -q -b main && git config user.email eval@example.com && git config user.name eval && git remote add origin https://example.com/acme/billing.git && git add -A && git commit -qm "initial billing" )
DATA=".ravend-home/projects/example.com-acme-shop/specs/receipt-name"
[ "${1:-}" = review ] || exit 0
mkdir -p $DATA
cat > $DATA/spec.md <<'MD'
---
slug: receipt-name
title: Customer name in the receipt line
tier: small
status: review
source: prompt
branch: feat/receipt-name
created: 2026-11-05
---
# Customer name in the receipt line
## Problem
Support cannot tell whose receipt a line is. The line must show the customer's name right after the order id.
## Acceptance criteria
- AC1 [unit]: Given an order with a customer name, when receiptLine(order) runs, then the line is id;customer name;total in cents;coupon.
## Tasks
- [x] T1: Add the customer name to the receipt line — files: src/receipt.js, test/receipt.test.js — proves: AC1 — deps: none
MD
git switch -qc feat/receipt-name
sed -i 's/order.id, order.totalCents/order.id, order.customerName, order.totalCents/' src/receipt.js
sed -i "s/id: 'o1', /id: 'o1', customerName: 'Ana', /; s/'o1;900/'o1;Ana;900/" test/receipt.test.js
node --test >/dev/null; git add -A && git commit -qm "feat(receipt): customer name in the line"
