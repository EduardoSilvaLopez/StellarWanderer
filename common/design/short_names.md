# Short names

A settlement whose name grows from a person and a virtue (the portal base) gets, when it is big enough, one word made of
the first parts of both: "Charlotte's Solicitude" becomes "Charesol". The same rules serve any later settlement that is
named this way.

## Spelling

- **No accents anywhere in names:** whatever does not exist in English is simplified (é becomes e, ü becomes u, ß becomes
  ss), in the people's name files and in the names of settlements, worlds and systems. The wiki keeps the original
  forms, as it is the authors' notes.

## The first part

- Every first name of the lists in `common/resources/people/*_names.txt` carries its first part after a comma:
  `Charlotte, Char`. The first part is what the name starts with up to the end of its first syllable, with the consonant
  that closes it (a closed syllable, not the dictionary's): Sam, Ken, Jeff, Hao (Chinese names go by their pinyin
  syllable), a one-syllable name whole (Grace, Jean). It is generated once, by a rule, and **corrected by hand in the
  list**, which is the source of truth: a wrong one is changed there.
- The words the settlement is named from carry theirs the same way (`portal_base_names` of the political entity:
  `("Solicitude", "Sol")`). The one exception written in code is "Protecting", whose first part is "Pro".
- `person.first_part(name)` reads it; a name that is in no list gives itself.

## The joining

The two parts are joined with the second in lower case. If the first ends in a consonant and the second starts with one,
an "e" goes between them (Char + sol = Charesol); a final y counts as a vowel. This is a first, simple rule, to be
improved later.
