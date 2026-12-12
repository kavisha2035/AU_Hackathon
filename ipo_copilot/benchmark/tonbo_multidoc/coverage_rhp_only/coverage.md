# Field coverage (spec_rhp_only.yaml: 1 document(s))

Status per catalogue field for the supplied document set. MISSING (looked for, not found or only a placeholder) and NOT_APPLICABLE (the document says the item does not apply) are reported separately; NOT_APPLICABLE is not a gap.

| Category | Fields | Extracted | Low conf. | Conflict | MISSING | NOT_APPLICABLE | Concepts not implemented |
|---|---|---|---|---|---|---|---|
| issuer | 11 | 11 | 0 | 0 | 0 | 0 | 4 |
| issue | 30 | 12 | 0 | 0 | 17 | 1 | 2 |
| financial | 201 | 195 | 0 | 0 | 6 | 0 | 3 |
| valuation | 10 | 0 | 0 | 0 | 10 | 0 | 2 |
| market | 2 | 2 | 0 | 0 | 0 | 0 | 2 |
| risk | 6 | 6 | 0 | 0 | 0 | 0 | 3 |
| objects_of_issue | 2 | 0 | 0 | 0 | 1 | 1 | 1 |
| anchor | 12 | 1 | 0 | 0 | 11 | 0 | 2 |
| **total** | 274 | 227 | 0 | 0 | 45 | 2 | 19 |

## issuer

| Field | Source (catalogue) | Cited (document p.page) | Value | Status |
|---|---|---|---|---|
| company_name | rhp: Cover and front matter | rhp-001 p1 | TONBO IMAGING INDIA LIMITED | EXTRACTED |
| cin | rhp: Cover and front matter | rhp-001 p1 | U26700KA2003PLC033043 | EXTRACTED |
| registered_office | rhp: Cover and front matter | rhp-001 p3 | No.3 Chikkayellappa Tower-II, 1st C Main, Sarjap | EXTRACTED |
| corporate_office | rhp: Cover and front matter; prospectus | rhp-001 p3 | No. 235, 18th Main, 6th Block, Koramangala, Beng | EXTRACTED |
| date_of_incorporation | rhp: Cover and front matter; prospectus | rhp-001 p3 | 2003-12-18 | EXTRACTED |
| compliance_officer | rhp: Cover and front matter; prospectus | rhp-001 p3 | Ankita Agarwalla | EXTRACTED |
| issuer_email | rhp: Cover and front matter; prospectus | rhp-001 p3 | compliance@tonboimaging.com | EXTRACTED |
| issuer_website | rhp: Cover and front matter; prospectus | rhp-001 p3 | www.tonboimaging.com | EXTRACTED |
| promoters_names | rhp: Cover and front matter; prospectus | rhp-001 p1 | ANKIT KUMAR, ARVIND KONDANGI LAKSHMIKUMAR AND CE | EXTRACTED |
| statutory_auditor | rhp: Definitions and Abbreviations; prospectus | rhp-001 p8 | Kalyanasundaram & Associates | EXTRACTED |
| registrar_to_offer | rhp: Cover and front matter; prospectus | rhp-001 p2 | KFin Technologies Limited | EXTRACTED |

Not implemented:
- **Book running lead managers**: Several entities with contact blocks in one table; no single-value pattern that is safe across layouts, so none was added.
- **Directors and key managerial personnel**: Narrative/tabular section with variable structure; not extracted. Reviewer or narrative step.
- **Industry / business description**: Narrative sections (Our Business, Industry Overview); not a field. Drafted by the narrative step from public RHP text or left to the reviewer.
- **Subsidiaries and group companies**: Names only appear in running text/definitions; no reliable pattern, so none was added.

## issue

| Field | Source (catalogue) | Cited (document p.page) | Value | Status |
|---|---|---|---|---|
| rhp_date | rhp: Cover and front matter | rhp-001 p1 | October 10, 2026 | EXTRACTED |
| issue_type | rhp: Cover and front matter | rhp-001 p1 | 100% Book Built Offer | EXTRACTED |
| eligibility_regulation | rhp: Cover and front matter; prospectus | rhp-001 p1 | Regulation 6(1) | EXTRACTED |
| price_band_lower | rhp: Terms of the Offer, The Offer, Basic Terms of the Offer; basis_for_offer_price; price_band_ad; prospectus | - | - | MISSING — not disclosed in the RHP ([●] placeholder), p476: ₹2 and the Offer Price at the lower end of Price Band is ₹[●] per Equity Share and at the h |
| price_band_upper | rhp: Terms of the Offer, The Offer, Basic Terms of the Offer; basis_for_offer_price; price_band_ad; prospectus | - | - | MISSING — not disclosed in the RHP ([●] placeholder), p476: ] per Equity Share and at the higher end of the Price Band is ₹[●] per Equity Share. The Anchor  |
| offer_price | post_offer_report; prospectus | - | - | MISSING — not found in: no registered document of a type that carries it |
| premium_per_share | prospectus | - | - | MISSING — not found in: no registered document of a type that carries it |
| fresh_issue_size | rhp: Objects of the Offer, The Offer | rhp-001 p142 | - | NOT_APPLICABLE — ng Utilisation of Funds Since the Offer is an Offer for Sale and our Company will not receive any proceeds from the Offer, our Company i |
| offer_for_sale_shares | rhp: Capital Structure | rhp-001 p111 | 12174046 | EXTRACTED |
| offer_size_inr_mn | post_offer_report; prospectus | - | - | MISSING — not found in: no registered document of a type that carries it |
| net_offer_shares | prospectus | - | - | MISSING — not found in: no registered document of a type that carries it |
| qib_portion_shares | prospectus | - | - | MISSING — not found in: no registered document of a type that carries it |
| nii_portion_shares | prospectus | - | - | MISSING — not found in: no registered document of a type that carries it |
| retail_portion_shares | prospectus | - | - | MISSING — not found in: no registered document of a type that carries it |
| employee_reservation_shares | rhp: Capital Structure | rhp-001 p111 | 14000 | EXTRACTED |
| employee_discount_per_share | prospectus | - | - | MISSING — not found in: no registered document of a type that carries it |
| face_value_per_share | rhp: Cover and front matter | rhp-001 p2 | 2 | EXTRACTED |
| bid_lot_size | rhp: Definitions and Abbreviations; price_band_ad; prospectus | - | - | MISSING — not disclosed in the RHP ([●] placeholder), p10: Form, as the context requires Bid Lot [●] Equity Shares of face value ₹2 each and in  |
| bid_open_date | price_band_ad; prospectus | - | - | MISSING — not found in: no registered document of a type that carries it |
| bid_close_date | price_band_ad; prospectus | - | - | MISSING — not found in: no registered document of a type that carries it |
| listing_date | basis_of_allotment; post_offer_report | - | - | MISSING — not found in: no registered document of a type that carries it |
| subscription_times | post_offer_report | - | - | MISSING — not found in: no registered document of a type that carries it |
| authorised_equity_shares | rhp: Capital Structure | rhp-001 p111 | 57487500 | EXTRACTED |
| pre_offer_shares | rhp: Capital Structure | rhp-001 p111 | 57282100 | EXTRACTED |
| post_issue_shares | rhp: Capital Structure | rhp-001 p111 | 57282100 | EXTRACTED |
| securities_premium_before_offer | rhp: Capital Structure | rhp-001 p111 | 3240883137.00 | EXTRACTED |
| promoters_shares_pre_offer | rhp: Capital Structure | rhp-001 p124 | 9982600 | EXTRACTED |
| promoters_percent_pre_offer | rhp: Capital Structure | rhp-001 p124 | 17.43 | EXTRACTED |
| public_shareholding_post_issue | rhp: Capital Structure | - | - | MISSING |
| qib_holding_on_allotment_pct | post_offer_report | - | - | MISSING — not found in: no registered document of a type that carries it |

Not implemented:
- **Selling shareholders and their offered shares**: Multi-row table with names; not extracted (the offer-for-sale total is).
- **Minimum application amount**: Derived (lot size x price); calculated, not extracted.

## financial

| Field | Source (catalogue) | Cited (document p.page) | Value | Status |
|---|---|---|---|---|
| revenue_from_operations_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p94 | 3626.48 | EXTRACTED |
| other_income_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p94 | 72.91 | EXTRACTED |
| total_income_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p94 | 3699.39 | EXTRACTED |
| cost_of_materials_consumed_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p94 | 1655.54 | EXTRACTED |
| changes_in_inventories_of_finished_goods_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p94 | 119.69 | EXTRACTED |
| employee_benefits_expense_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p94 | 495.83 | EXTRACTED |
| finance_costs_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p94 | 106.16 | EXTRACTED |
| depreciation_and_amortisation_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p94 | 313.35 | EXTRACTED |
| other_expenses_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p94 | 309.24 | EXTRACTED |
| total_expenses_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p94 | 2999.80 | EXTRACTED |
| profit_before_exceptional_items_and_tax_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p94 | 699.59 | EXTRACTED |
| exceptional_items_fy26 | rhp: Summary Financial Information, Restated Financial Information | - | - | MISSING |
| restated_profit_before_tax_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p94 | 699.59 | EXTRACTED |
| current_tax_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p94 | 170.62 | EXTRACTED |
| mat_credit_fy25 | rhp: Summary Financial Information, Restated Financial Information | - | - | MISSING |
| mat_credit_fy26 | rhp: Summary Financial Information, Restated Financial Information | - | - | MISSING |
| deferred_tax_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p94 | 20.16 | EXTRACTED |
| total_other_comprehensive_income_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p94 | 0.22 | EXTRACTED |
| total_comprehensive_income_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p94 | 509.02 | EXTRACTED |
| restated_pat_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p94 | 508.80 | EXTRACTED |
| property_plant_and_equipment_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p92 | 248.03 | EXTRACTED |
| right_of_use_assets_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p92 | 75.74 | EXTRACTED |
| intangible_assets_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p92 | 1627.01 | EXTRACTED |
| capital_work_in_progress_fy24 | rhp: Summary Financial Information, Restated Financial Information | - | - | MISSING |
| capital_work_in_progress_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p92 | 123.96 | EXTRACTED |
| other_non_current_assets_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p92 | 28.80 | EXTRACTED |
| total_non_current_assets_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p92 | 2709.46 | EXTRACTED |
| inventories_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p92 | 2194.85 | EXTRACTED |
| trade_receivables_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p92 | 2116.63 | EXTRACTED |
| cash_and_bank_balances_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p92 | 161.79 | EXTRACTED |
| other_bank_balances_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p92 | 224.53 | EXTRACTED |
| loans_current_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p92 | 7.26 | EXTRACTED |
| other_current_assets_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p92 | 331.25 | EXTRACTED |
| total_current_assets_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p92 | 5115.52 | EXTRACTED |
| total_assets_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p92 | 7824.98 | EXTRACTED |
| equity_share_capital_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p92 | 114.56 | EXTRACTED |
| other_equity_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p92 | 5417.03 | EXTRACTED |
| total_equity_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p92 | 5531.59 | EXTRACTED |
| long_term_borrowings_fy25 | rhp: Summary Financial Information, Restated Financial Information | - | - | MISSING |
| long_term_borrowings_fy26 | rhp: Summary Financial Information, Restated Financial Information | - | - | MISSING |
| long_term_lease_liabilities_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p92 | 68.54 | EXTRACTED |
| deferred_tax_liabilities_net_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p92 | 99.97 | EXTRACTED |
| non_current_provisions_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p92 | 187.70 | EXTRACTED |
| total_non_current_liabilities_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p92 | 356.21 | EXTRACTED |
| short_term_borrowings_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p92 | 1160.64 | EXTRACTED |
| short_term_lease_liabilities_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p92 | 18.50 | EXTRACTED |
| trade_payables_msme_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p92 | 61.06 | EXTRACTED |
| trade_payables_others_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p92 | 273.37 | EXTRACTED |
| short_term_provisions_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p92 | 185.53 | EXTRACTED |
| other_current_liabilities_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p93 | 237.18 | EXTRACTED |
| total_current_liabilities_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p93 | 1937.18 | EXTRACTED |
| total_liabilities_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p93 | 2293.39 | EXTRACTED |
| total_equity_and_liabilities_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p93 | 7824.98 | EXTRACTED |
| operating_profit_before_working_capital_changes_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p95 | 1108.20 | EXTRACTED |
| cash_generated_from_operating_activities_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p95 | -480.16 | EXTRACTED |
| income_taxes_paid_net_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p95 | -152.00 | EXTRACTED |
| net_cash_from_operating_activities_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p95 | -632.16 | EXTRACTED |
| payments_for_purchase_of_ppe_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p95 | -47.88 | EXTRACTED |
| interest_received_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p95 | 70.80 | EXTRACTED |
| net_cash_from_investing_activities_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p95 | -322.65 | EXTRACTED |
| net_cash_from_financing_activities_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p95 | 321.90 | EXTRACTED |
| net_increase_in_cash_and_equivalents_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p95 | -632.91 | EXTRACTED |
| cash_equivalents_at_beginning_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p95 | 1019.24 | EXTRACTED |
| cash_equivalents_at_end_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p96 | 386.32 | EXTRACTED |
| basic_eps_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p94 | 9.19 | EXTRACTED |
| diluted_eps_fy26 | rhp: Summary Financial Information, Restated Financial Information | rhp-001 p94 | 8.88 | EXTRACTED |
| ebitda_fy26 | rhp: Other Financial Information | rhp-001 p409 | 1046.18 | EXTRACTED |
| net_worth_fy26 | rhp: Other Financial Information | rhp-001 p409 | 5531.59 | EXTRACTED |
| return_on_net_worth_pct_fy26 | rhp: Other Financial Information | rhp-001 p409 | 9.75 | EXTRACTED |
| nav_per_equity_share_fy26 | rhp: Other Financial Information | rhp-001 p409 | 96.57 | EXTRACTED |

Not implemented:
- **Margins**: Calculated deterministically by the calculation engine (pat_margin, revenue_growth, roe, roce, debt_to_equity, ...) from the extracted lines above; they are metrics, not extracted fields.
- **Company-reported KPI table (gross profit**: Header cells carry the date inside the cell text ('For the period ended March 31, 2026#') and the serial-number column looks like data, so the period-aware row reader abstains; reading it by fixed column position would be a guess about column order. Not implemented.
- **Accounting ratios note (Note 54)**: Table extracts as interleaved text with no recoverable row/column structure; not implemented.

## valuation

| Field | Source (catalogue) | Cited (document p.page) | Value | Status |
|---|---|---|---|---|
| pe_basic_at_floor | rhp: Basis for Offer Price; basis_for_offer_price; price_band_ad; prospectus | - | - | MISSING — not disclosed in the RHP ([●] placeholder), p144: the Cap Price (no. of times)* Based on basic EPS for Fiscal 2026 [●] [●] Based on diluted EPS for  |
| pe_basic_at_cap | basis_for_offer_price; price_band_ad; prospectus | - | - | MISSING — not found in: no registered document of a type that carries it |
| pe_diluted_at_floor | basis_for_offer_price; price_band_ad; prospectus | - | - | MISSING — not found in: no registered document of a type that carries it |
| pe_diluted_at_cap | basis_for_offer_price; price_band_ad; prospectus | - | - | MISSING — not found in: no registered document of a type that carries it |
| industry_pe_highest | basis_for_offer_price; prospectus | - | - | MISSING — not found in: no registered document of a type that carries it |
| industry_pe_lowest | basis_for_offer_price; prospectus | - | - | MISSING — not found in: no registered document of a type that carries it |
| industry_pe_average | basis_for_offer_price; price_band_ad; prospectus | - | - | MISSING — not found in: no registered document of a type that carries it |
| weighted_average_ronw_pct | basis_for_offer_price; price_band_ad | - | - | MISSING — not found in: no registered document of a type that carries it |
| post_offer_mcap_at_floor_inr_mn | price_band_ad | - | - | MISSING — not found in: no registered document of a type that carries it |
| post_offer_mcap_at_cap_inr_mn | price_band_ad | - | - | MISSING — not found in: no registered document of a type that carries it |

Not implemented:
- **P/B**: Calculated by the calculation engine from price and extracted statements; not extracted fields.
- **Peer-by-peer comparison table**: Per-peer rows (revenue, EPS, P/E, RoNW, NAV) with company names are not extracted; only the summary statistics are.

## market

| Field | Source (catalogue) | Cited (document p.page) | Value | Status |
|---|---|---|---|---|
| listing_exchanges | rhp: Cover and front matter; prospectus | rhp-001 p2 | BSE Limited (“BSE”) and National Stock Exchange  | EXTRACTED |
| designated_stock_exchange | rhp: Cover and front matter; basis_of_allotment; prospectus | rhp-001 p2 | NSE | EXTRACTED |

Not implemented:
- **NSE/BSE issue information and post-anchor parameters (date- and time-stamped)**: Needs market_snapshot documents. None was supplied and the layout of the exchange pages is unknown, so no parser or fields were invented; stale-data checking exists for snapshot documents.
- **Post-listing prices and index data**: The Post-Offer Report prints NA for these; there is nothing to extract for this issue.

## risk

| Field | Source (catalogue) | Cited (document p.page) | Value | Status |
|---|---|---|---|---|
| promoter_pledge | rhp: Capital Structure | rhp-001 p119 | none of the Equity Shares held by our Promoters  | EXTRACTED |
| litigation_criminal_against_company | rhp: Risk Factors; prospectus | rhp-001 p62 | 0 | EXTRACTED |
| litigation_tax_against_company | rhp: Risk Factors; prospectus | rhp-001 p62 | 6 | EXTRACTED |
| litigation_regulatory_against_company | rhp: Risk Factors; prospectus | rhp-001 p62 | 0 | EXTRACTED |
| litigation_amount_against_company_inr_mn | rhp: Risk Factors; prospectus | rhp-001 p62 | 35.62 | EXTRACTED |
| contingent_liabilities_total_inr_mn | rhp: Summary of Contingent Liabilities; prospectus | rhp-001 p97 | 789.34 | EXTRACTED |

Not implemented:
- **Litigation against directors**: Only the company-level row of the summary table is read; the other rows are not extracted.
- **Risk factor text and ranking**: Narrative; belongs to the reviewer / narrative step, not to a numeric or fact field.
- **Auditor qualifications and emphasis of matter**: Free text inside the auditor's report; not extracted.

## objects_of_issue

| Field | Source (catalogue) | Cited (document p.page) | Value | Status |
|---|---|---|---|---|
| offer_expenses_inr_mn | rhp: Objects of the Offer; prospectus | - | - | MISSING — not disclosed in the RHP ([●] placeholder), p139: 8. Offer-related Expenses The Offer expenses are estimated to be approximately ₹[●] million. The expenses in rela |
| proceeds_to_company_inr_mn | rhp: Objects of the Offer | rhp-001 p139 | - | NOT_APPLICABLE — s by the Selling Shareholders Our Company will not receive any proceeds from the Offer (the “Offer Proceeds”) and th |

Not implemented:
- **Utilisation of fresh-issue proceeds**: Reported through fresh_issue_size and proceeds_to_company_inr_mn: for an offer for sale both are NOT_APPLICABLE per the document. For an issue with a fresh component the object-wise schedule is a table that is not extracted.

## anchor

| Field | Source (catalogue) | Cited (document p.page) | Value | Status |
|---|---|---|---|---|
| anchor_price | anchor_letter; basis_of_allotment; prospectus | - | - | MISSING — not found in: no registered document of a type that carries it |
| anchor_shares | anchor_letter; basis_of_allotment; prospectus | - | - | MISSING — not found in: no registered document of a type that carries it |
| anchor_investors | basis_of_allotment | - | - | MISSING — not found in: no registered document of a type that carries it |
| anchor_applications | basis_of_allotment | - | - | MISSING — not found in: no registered document of a type that carries it |
| anchor_bidding_date | price_band_ad; prospectus | - | - | MISSING — not found in: no registered document of a type that carries it |
| anchor_alloc_fis_banks_shares | basis_of_allotment | - | - | MISSING — not found in: no registered document of a type that carries it |
| anchor_alloc_mf_shares | basis_of_allotment | - | - | MISSING — not found in: no registered document of a type that carries it |
| anchor_alloc_ic_shares | basis_of_allotment | - | - | MISSING — not found in: no registered document of a type that carries it |
| anchor_alloc_nbfc_shares | basis_of_allotment | - | - | MISSING — not found in: no registered document of a type that carries it |
| anchor_alloc_aif_shares | basis_of_allotment | - | - | MISSING — not found in: no registered document of a type that carries it |
| anchor_alloc_row_total_shares | basis_of_allotment | - | - | MISSING — not found in: no registered document of a type that carries it |
| anchor_lockin_terms | rhp: Capital Structure; prospectus | rhp-001 p126 | 50% of the Equity Shares Allotted to Anchor Inve | EXTRACTED |

Not implemented:
- **Investor-level anchor allocation (names**: Comes from the anchor allocation file. Only the exchange notice (totals) was supplied, so no investor list exists to parse. The calculation engine takes such a list when entered.
- **Allocation categories after the fifth column**: The Basis of Allotment text layer has nine values under ten headings, so columns after the fifth cannot be assigned by position; only the row total is read.
