# Northstar Product Stability Handbook (2026 Edition)
- **Effective Date:** 2026-09-01 (Aligned with SOP-01 v3.2)

## Product Class Stability Ceilings
| Product Class | Standard Band | Max Cumulative Excursion | Peak Temp Ceiling | Zero-Tolerance Rule |
| :--- | :--- | :--- | :--- | :--- |
| **Biologic** (`PRD-101`..`108`) | `2°C to 8°C` | Product-specific: **4h to 12h** (check `products.csv`!) | `15°C` (`20°C` for `PRD-106`) | **Any reading < 0.0°C = immediate terminal breach** |
| **mRNA_Vaccine** (`PRD-201`,`202`,`205`) | `-80°C to -60°C` | **3h to 4h cumulative** | `-50°C` | Thaw above -50°C or > cumulative budget = terminal |
| **mRNA_Vaccine** (`PRD-203`,`204`) | `-25°C to -15°C` | **5h to 6h cumulative** | `-10°C` | Cumulative limit includes prior hub excursion |
| **Controlled_Substance** (`PRD-301`..`306`) | Ambient or `2–8°C` | `6h` (cold) / `24h` (ambient) | Product-specific | Subject to SOP-04 DEA/EMA/CDSCO statutory law |
| **Gene_Therapy** (`PRD-401`..`403`) | `-80°C` or `-196°C` | **1h to 2h cumulative** | Product-specific | **Mandatory QA QP review on ANY anomaly** |
| **Diagnostics_Ambient** (`PRD-501`..`506`) | `15–25°C` or `2–8°C` | `24h to 72h` | `35°C` (`20°C` chilled) | Non-clinical supply; standard commercial flow |

*Note: Always verify product-level `max_cumulative_excursion_hours` in `products.csv` — for example, `PRD-108` (OphthaVEGF-20) has only a 4h limit, while `PRD-101` has 12h.*
