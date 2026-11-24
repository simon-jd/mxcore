# Vectors

Generated offline by `model/gen_vectors.py`; every expected value comes from `model/mxref.py` (exact rationals, one
RNE rounding). Format: `contracts/mx_dot.md` (`<a_elems> <a_scale> <b_elems> <b_scale> <expected>`, lowercase hex,
element 31 first; `#` starts a comment).

Regenerate (byte-identical):

```sh
uv run python -m model.gen_vectors --out vectors/ --seed 1 --random 100000
```

| File | Lines | Content |
|---|---|---|
| `directed.vec` | 1276 | Directed cases; each line ends with `# <kind>` |
| `random_s1.vec` | 100000 | Seed 1 random set |

Directed kinds: `nan_a`, `nan_b`, `nan_both` (NaN scale on either/both sides, with zero, max and mixed blocks);
`zero_sum`, `all_neg_zero` (S = 0 by cancellation or −0 elements → +0); `overflow_pos`, `overflow_neg` (max blocks with
scale 0xFE → ±Inf); `tie_sub_up`, `tie_sub_down` (exact ties between two subnormals, E = −150 … −163);
`signed_zero` (|V| ≤ half the smallest subnormal → zero with the sign of S); `normal_exact` (e.g. S = 5, sa = sb = 127
→ 1.25); `code_pair` (every E2M1 code against every code in all 32 lanes, sa = sb = 127); `lane` (one non-zero lane
at each position); `max_s_pos`, `max_s_neg` (|S| = 4608); `scale_pair` (all pairs of scales 0, 1, 126, 127, 128, 253,
254, 0xFF with four blocks); `sub_boundary` (msb(S) + E swept from −152 to −124 across the smallest normal);
`overflow_ulp` (msb(S) + E ∈ {126, 127, 128}: last finite binades and the first overflow).

Since |S| < 2^13 a result has at most 13 significant bits, so the largest finite FP32 (24 bits) is not reachable;
the closest overflow cases are 4095·2^116 (finite) vs 4096·2^116 = 2^128 (Inf).

Random kinds (seeded `random.Random(seed)`): 50 % `uniform` codes; 25 % `sparse` (one block has ≤ 4 non-zero
elements, zeros are +0 or −0); 25 % `cancel` (10–16 lane pairs with equal and opposite products, the remaining lanes
sparse). Each scale independently: 70 % uniform in 100–154, 30 % from the boundary list above.
