def place(parts):
    columns = ceil(sqrt(len(parts)))
    return [(192 * (i % columns), 192 * (i // columns), 0) for i in range(len(parts))]
