# Stripe Sandbox Catalog (Products & Prices)

- **Stripe Sandbox Account**: `VoiceBridge sandbox` (`acct_1Ud2e3Fxa7iRSDle`)
- **Môi trường**: Sandbox / Test Mode
- **Ngày tạo**: `2026-11-21`
- **Nguồn đối chiếu**: [entitlements.py](../apps/backend/app/schemas/entitlements.py), [01-business-requirements-and-billing.md](./specs/01-business-requirements-and-billing.md)

> [!NOTE]
> File này chỉ lưu các định danh công khai (`Product ID`, `Price ID`, `Lookup Key`) để phục vụ cấu hình và đối soát. **Tuyệt đối không lưu** API keys (`sk_test_*`, `rk_test_*`) hoặc webhook signing secrets (`whsec_*`) trong tài liệu này.

---

## 1. Subscription Plans (Recurring Monthly — USD)

Gói `FREE` (`$0`) không tạo Price trên Stripe (`plans.stripe_price_id = NULL`).

| Code | Tên Product | Giá / tháng | Credits / tháng | Bonus Top-up | Product ID | Price ID (`stripe_price_id`) | Lookup Key |
| :--- | :--- | :---: | :---: | :---: | :--- | :--- | :--- |
| `PRO` | VoiceBridge Pro | `$19.00` | `1,800 Cr` | `+5%` | `prod_VfQ6IgU193d30J` | `price_1Ue5G9Fxa7iRSDle2uAOYccu` | `plan_pro_monthly` |
| `BUSINESS` | VoiceBridge Business | `$59.00` | `6,000 Cr` | `+10%` | `prod_VfQ6QcEuZMQFYf` | `price_1Ue5GCFxa7iRSDleRkIAYxUf` | `plan_business_monthly` |
| `ENTERPRISE` | VoiceBridge Enterprise | `$199.00` | `21,000 Cr` | `+15%` | `prod_VfQ68eNgRy41LS` | `price_1Ue5GFFxa7iRSDleXVaC7pIs` | `plan_enterprise_monthly` |

---

## 2. Credit Packs (One-Time Top-up — USD, Không hết hạn)

| Code | Tên Product | Giá (USD) | Base Credits | Product ID | Price ID (`stripe_price_id`) | Lookup Key |
| :--- | :--- | :---: | :---: | :--- | :--- | :--- |
| `PACK_S` | Starter Pack | `$10.00` | `1,000 Cr` | `prod_VfQ69SoddyaQtV` | `price_1Ue5GIFxa7iRSDleawAd7oVn` | `pack_s_onetime` |
| `PACK_M` | Growth Pack | `$30.00` | `3,000 Cr` | `prod_VfQ6eCVRBFPsu4` | `price_1Ue5GKFxa7iRSDleDF3XSmd3` | `pack_m_onetime` |
| `PACK_L` | Scale Pack | `$100.00` | `10,000 Cr` | `prod_VfQ6uNwGck7Ln8` | `price_1Ue5GNFxa7iRSDle6Lm9J8Um` | `pack_l_onetime` |

---

## 3. Metadata đã gắn trên Stripe

- **Plans**:
  - Product metadata: `item_type=plan`, `plan_code=<CODE>`, `monthly_credits=<CREDITS>`
  - Price metadata: `plan_code=<CODE>`
- **Credit Packs**:
  - Product metadata: `item_type=pack`, `pack_code=<CODE>`, `base_credits=<CREDITS>`
  - Price metadata: `pack_code=<CODE>`
- Tất cả 6 Products đều đã gán `default_price` tương ứng với Price ID ở trên.

---

## 4. SQL đồng bộ `stripe_price_id` cho PostgreSQL Local / Dev

```sql
UPDATE plans SET stripe_price_id = 'price_1Ue5G9Fxa7iRSDle2uAOYccu' WHERE code = 'PRO';
UPDATE plans SET stripe_price_id = 'price_1Ue5GCFxa7iRSDleRkIAYxUf' WHERE code = 'BUSINESS';
UPDATE plans SET stripe_price_id = 'price_1Ue5GFFxa7iRSDleXVaC7pIs' WHERE code = 'ENTERPRISE';

UPDATE credit_packs SET stripe_price_id = 'price_1Ue5GIFxa7iRSDleawAd7oVn' WHERE code = 'PACK_S';
UPDATE credit_packs SET stripe_price_id = 'price_1Ue5GKFxa7iRSDleDF3XSmd3' WHERE code = 'PACK_M';
UPDATE credit_packs SET stripe_price_id = 'price_1Ue5GNFxa7iRSDle6Lm9J8Um' WHERE code = 'PACK_L';
```
