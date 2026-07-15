A good way to approach it is to separate the problem into clear rules before writing code.

### Step 1: Define the behavior

Suppose the function receives two DNA sequences of equal length:

```python
seq1 = "ACGTNA"
seq2 = "ATGTCA"
```

A mismatch occurs when:

* The bases are different, **and**
* Neither base is unknown.

If the unknown base is represented by `"N"`, then positions containing `"N"` in either sequence are ignored.

For the example above:

| Position | seq1 | seq2 | Count? |
| -------: | :--: | :--: | :----: |
|        1 |   A  |   A  |   No   |
|        2 |   C  |   T  |   Yes  |
|        3 |   G  |   G  |   No   |
|        4 |   T  |   T  |   No   |
|        5 |   N  |   C  | Ignore |
|        6 |   A  |   A  |   No   |

Result: **1 mismatch**

---

### Step 2: Iterate through both sequences together

Python's `zip()` is ideal here because it pairs corresponding characters:

```python
for base1, base2 in zip(seq1, seq2):
    ...
```

---

### Step 3: Ignore unknown bases

Inside the loop:

```python
if base1 == "N" or base2 == "N":
    continue
```

The `continue` statement skips to the next position.

---

### Step 4: Count mismatches

If the bases are different:

```python
if base1 != base2:
    mismatches += 1
```

---

### Step 5: Put it together

```python
def count_mismatches(seq1, seq2):
    if len(seq1) != len(seq2):
        raise ValueError("Sequences must have equal length.")

    mismatches = 0

    for base1, base2 in zip(seq1, seq2):
        if base1 == "N" or base2 == "N":
            continue
        if base1 != base2:
            mismatches += 1

    return mismatches
```

Example:

```python
>>> count_mismatches("ACGTNA", "ATGTCA")
1

>>> count_mismatches("ACGT", "TGCA")
4

>>> count_mismatches("ANGT", "ACNT")
0
```

### Optional refinement

Once you're comfortable with the loop version, the same logic can be written more compactly:

```python
def count_mismatches(seq1, seq2):
    if len(seq1) != len(seq2):
        raise ValueError("Sequences must have equal length.")

    return sum(
        b1 != b2
        for b1, b2 in zip(seq1, seq2)
        if b1 != "N" and b2 != "N"
    )
```

The first version is generally easier to understand and is often preferred for coursework unless your professor specifically encourages more compact Python idioms.
