import re

COORD = re.compile(r'(\d{2})(\d{2})(\d{2}(?:\.\d+)?)([NS])\s+(\d{3})(\d{2})(\d{2}(?:\.\d+)?)([EW])')


def dms(m):
    lat = int(m.group(1)) + int(m.group(2)) / 60 + float(m.group(3)) / 3600
    lon = int(m.group(5)) + int(m.group(6)) / 60 + float(m.group(7)) / 3600
    if m.group(4) == 'S':
        lat = -lat
    if m.group(8) == 'W':
        lon = -lon
    return round(lat, 6), round(lon, 6)


HEADER = re.compile(r'(Federal Air Transport Agency|AIRAC AMDT|^\s*AIP\s*$|^\s*RUSSIA\b|ENR \d|^\s*\d{2} [A-Z]{3} \d{2}\s*$|^\s*1\s+2\s+3)')


def is_header(line):
    s = line.strip()
    if not s:
        return True
    if re.fullmatch(r'(AIP|RUSSIA|РОССИЯ|АИП)(\s+.*)?', s) and len(s) < 120 and re.search(r'\d{2} [A-Z]{3} \d{2}|ENR|AIP|RUSSIA', s):
        return True
    if 'Federal Air Transport Agency' in s or s.startswith('AIRAC AMDT'):
        return True
    if re.fullmatch(r'(ENR [\d.]+-\d+\s+)?(AIP|RUSSIA)?\s*(\d{2} [A-Z]{3} \d{2})?', s):
        return True
    if re.search(r'\b\d{2} [A-Z]{3} \d{2}\b', s) and re.search(r'RUSSIA|AIP|ENR|AD|GEN', s):
        return True
    if re.fullmatch(r'[\d\s]+', s):
        return True
    return False


def norm(s):
    """Fix Cyrillic look-alike letters used inside Latin coordinates/units (e.g. 0302011Е, 3 КМ)."""
    s = re.sub(r'(?<=\d)Е', 'E', s)
    s = re.sub(r'(?<=\d)Н', 'N', s)
    s = re.sub(r'(?<=\d)W', 'W', s)
    s = re.sub(r'(?<=[\d ])КМ\b', 'KM', s)
    s = re.sub(r'(?<=\d)(\s?)М\b', r'\1M', s)
    s = s.replace('АGL', 'AGL').replace('АMSL', 'AMSL')
    return s
