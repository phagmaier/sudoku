UNITS_BY_CELL = tuple((i // 9, 9 + i % 9, 18 + i // 27 * 3 + i % 9 // 3) for i in range(81))
PEERS = tuple(
    tuple(j for j, (r, c, b) in enumerate(UNITS_BY_CELL) if i != j and (r == row or c == column or b == box))
    for i, (row, column, box) in enumerate(UNITS_BY_CELL)
)
ALL_DIGITS = (1 << 9) - 1
DIGIT_BITS = (0, *(1 << i for i in range(9)))
