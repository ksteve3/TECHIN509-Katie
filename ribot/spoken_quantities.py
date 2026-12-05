"""Read explicit English whole-number quantities without guessing missing units."""

UNITS = dict(zip(("zero one two three four five six seven eight nine ten eleven twelve thirteen "
                  "fourteen fifteen sixteen seventeen eighteen nineteen").split(),range(20)))
TENS = dict(zip("twenty thirty forty fifty sixty seventy eighty ninety".split(),range(20,100,10)))


def whole_number(text):
    parts=text.casefold().replace("-"," ").split()
    if len(parts)==1 and parts[0].isdigit():
        return int(parts[0])
    if len(parts)==1 and parts[0] in (UNITS | TENS):
        return (UNITS | TENS)[parts[0]]
    if len(parts)==2 and parts[0] in TENS and 0<UNITS.get(parts[1],0)<10:
        return TENS[parts[0]]+UNITS[parts[1]]
    raise ValueError("Use a positive whole number for each quantity.")
