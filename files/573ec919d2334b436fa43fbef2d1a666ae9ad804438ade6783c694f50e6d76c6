"""How stored values read. They are kept under older names, which other programs read too, so only the display is changed."""
SHOWN = {
    'As chosen': 'As Set', 'Shake with the game': 'Follow Vibration', 'Controller colour': 'Controller Color', 'Battery level': 'Battery Level',
    'Player number': 'Player Number', 'All on': 'All On', 'Its own colours': 'Original', 'Same as the others': 'Default', 'Half pull': 'Half Pull',
    'Mute / unmute': 'Mute', 'Performance overlay': 'Performance Overlay', 'Volume up': 'Volume Up', 'Volume down': 'Volume Down', 'Grey': 'Gray',
    'Neon blue': 'Neon Blue', 'Neon red': 'Neon Red', 'Neon yellow': 'Neon Yellow', 'Neon green': 'Neon Green', 'Neon pink': 'Neon Pink',
    'Neon purple': 'Neon Purple', 'Neon orange': 'Neon Orange', 'Pastel pink': 'Pastel Pink', 'Pastel purple': 'Pastel Purple',
    'Transparent black': 'Transparent Black', 'Midnight black': 'Midnight Black', 'Cosmic red': 'Cosmic Red', 'Nova pink': 'Nova Pink',
    'Starlight blue': 'Starlight Blue', 'Galactic purple': 'Galactic Purple', 'Grey camouflage': 'Gray Camouflage', 'Volcanic red': 'Volcanic Red',
    'Cobalt blue': 'Cobalt Blue', 'Sterling silver': 'Sterling Silver', 'Chroma teal': 'Chroma Teal', 'Anniversary grey': 'Anniversary Gray'}


def shown(value):
    return SHOWN.get(value, value)


def title(text):
    """Title Case for names that come from tables in lower case: 'Left stick ↑' becomes 'Left Stick ↑'."""
    return ' '.join(w[:1].upper() + w[1:] if w.isalpha() and w not in ('of', 'and', 'the', 'or', 'as') else w for w in text.split(' '))
