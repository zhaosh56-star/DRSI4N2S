def cost(drawing):
    length = drawing['length'] / 150
    return (length + drawing['crossings'] + drawing['bends']) / max(1, drawing['connections'])
