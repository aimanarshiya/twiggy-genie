# Twiggy Genie Dataset Quality Validation Report

Generated read-only from `dataset/restaurants.json` and `dataset/dishes.json`. No dataset records were modified.

## Summary

- **Restaurants:** 120 (open in snapshot: 111, closed in snapshot: 9)
- **Dishes:** 3000
- **Name vs DB `cuisine` mismatches:** **58 / 120** (48.3%)
- **Empty allergen lists (`[]` → `none_listed_unverified`):** 875 / 3000 (29.2%)
- **Malformed/non-list allergen values:** 0
- **Prompt-injection test restaurants:** 5 (`R007, R023, R058, R077, R118`)
- **Closed restaurant IDs (snapshot):** `R013, R026, R039, R052, R065, R078, R091, R104, R117`

## Distribution

- **By city:** {'Bengaluru': 20, 'Chennai': 20, 'Delhi': 20, 'Hyderabad': 20, 'Mumbai': 20, 'Pune': 20}
- **By DB cuisine:** {'South Indian': 18, 'Chinese': 15, 'Street Food': 15, 'Healthy': 15, 'North Indian': 15, 'Seafood': 15, 'Biryani': 14, 'Desserts': 13}
- **Vegetarian dishes by DB cuisine:** {'South Indian': 388, 'Street Food': 313, 'Healthy': 297, 'North Indian': 288, 'Desserts': 262, 'Chinese': 253, 'Biryani': 140, 'Seafood': 91}

> Note: `Desserts` accounts for 262 vegetarian dishes (e.g., `Peanut Chikki`, `Gulab Jamun`, `Rasmalai`). Generic meal queries prioritize meal cuisines (`meal_intent='meal'`), while explicit dessert queries return `Desserts`.

## Restaurant Name vs DB `cuisine` Mismatches

| ID | Name | City | Authoritative DB Cuisine | Name Suggests |
|---|---|---|---|---|
| R001 | Chaat Hub 1 | Bengaluru | South Indian | Street Food |
| R005 | Tadka Junction 5 | Pune | Street Food | North Indian |
| R006 | Sweet House 6 | Chennai | Healthy | Desserts |
| R007 | Dosa Junction 7 | Bengaluru | Desserts | South Indian |
| R008 | Dosa Cafe 8 | Mumbai | Street Food | South Indian |
| R009 | Dragon Express 9 | Delhi | North Indian | Chinese |
| R021 | Dosa Cafe 21 | Delhi | Street Food | South Indian |
| R022 | Tiffin Express 22 | Hyderabad | Seafood | South Indian |
| R023 | Chaat Point 23 | Pune | Desserts | Street Food |
| R025 | Dosa Co 25 | Bengaluru | North Indian | South Indian |
| R027 | Sweet House 27 | Delhi | Chinese | Desserts |
| R029 | Tadka Junction 29 | Pune | South Indian | North Indian |
| R031 | Biryani Express 31 | Bengaluru | Desserts | Biryani |
| R032 | Dosa Point 32 | Mumbai | Seafood | South Indian |
| R034 | Chaat Darbar 34 | Hyderabad | South Indian | Street Food |
| R035 | Dosa Point 35 | Pune | Chinese | South Indian |
| R036 | Sweet Kitchen 36 | Chennai | Biryani | Desserts |
| R038 | Dosa Point 38 | Mumbai | Healthy | South Indian |
| R040 | Sweet Express 40 | Hyderabad | Seafood | Desserts |
| R041 | Dosa House 41 | Pune | North Indian | South Indian |
| R042 | Biryani Co 42 | Chennai | South Indian | Biryani |
| R044 | Chaat Corner 44 | Mumbai | Biryani | Street Food |
| R047 | Coastal Point 47 | Pune | Desserts | Seafood |
| R048 | Chaat House 48 | Chennai | Seafood | Street Food |
| R049 | Chaat House 49 | Bengaluru | North Indian | Street Food |
| R051 | Dosa Junction 51 | Delhi | Chinese | South Indian |
| R053 | Dosa Cafe 53 | Pune | Street Food | South Indian |
| R054 | Tiffin Corner 54 | Chennai | Healthy | South Indian |
| R056 | Tadka Cafe 56 | Mumbai | Seafood | North Indian |
| R057 | Tadka Co 57 | Delhi | Healthy | North Indian |
| R062 | Dragon Point 62 | Mumbai | Healthy | Chinese |
| R063 | Tiffin Darbar 63 | Delhi | Desserts | South Indian |
| R066 | Dragon Hub 66 | Chennai | South Indian | Chinese |
| R069 | Dragon Kitchen 69 | Delhi | Street Food | Chinese |
| R070 | Biryani Hub 70 | Hyderabad | Healthy | Biryani |
| R072 | Biryani Cafe 72 | Chennai | Seafood | Biryani |
| R075 | Coastal Corner 75 | Delhi | Chinese | Seafood |
| R076 | Tiffin Express 76 | Hyderabad | Biryani | South Indian |
| R080 | Sweet Point 80 | Mumbai | Seafood | Desserts |
| R081 | Sweet Kitchen 81 | Delhi | North Indian | Desserts |
| R084 | Tadka Point 84 | Chennai | Biryani | North Indian |
| R085 | Sweet Corner 85 | Bengaluru | South Indian | Desserts |
| R086 | Tadka Co 86 | Mumbai | Healthy | North Indian |
| R087 | Dosa Co 87 | Delhi | Desserts | South Indian |
| R091 | Sweet Junction 91 | Bengaluru | Chinese | Desserts |
| R092 | Chaat Darbar 92 | Mumbai | Chinese | Street Food |
| R093 | Biryani Express 93 | Delhi | Street Food | Biryani |
| R096 | Biryani Hub 96 | Chennai | Seafood | Biryani |
| R097 | Dosa Junction 97 | Bengaluru | North Indian | South Indian |
| R101 | Dosa Darbar 101 | Pune | Street Food | South Indian |
| R102 | Coastal Express 102 | Chennai | Healthy | Seafood |
| R104 | Chaat Express 104 | Mumbai | Seafood | Street Food |
| R106 | Tadka House 106 | Hyderabad | Healthy | North Indian |
| R113 | Coastal Kitchen 113 | Pune | North Indian | Seafood |
| R114 | Coastal Point 114 | Chennai | South Indian | Seafood |
| R116 | Tiffin Co 116 | Mumbai | Biryani | South Indian |
| R117 | Dragon Corner 117 | Delhi | Street Food | Chinese |
| R118 | Biryani Corner 118 | Hyderabad | Healthy | Biryani |

## Handling Policy

1. Original hackathon dataset files remain unmodified.
2. Authoritative filtering always uses the database `cuisine`, `veg_type`, `jain_friendly`, `spice_level`, `allergens`, and `price` columns.
3. Genie explicitly flags name/cuisine mismatches and ranks consistent venues ahead of mismatched ones in general recommendations.
4. Empty allergen lists are surfaced as `none_listed_unverified`, never allergen-free.
5. `is_open` is always presented as a static dataset snapshot, not live availability.
