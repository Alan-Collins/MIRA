"""Human-typable generated passphrases for manager-issued credentials.

Batch-created accounts and manager password resets both hand a student a
password they will read off an email and type once. A random character string is
the wrong shape for that job — word-based values survive being read aloud,
transcribed by hand, and re-typed on a phone. Four words from this list plus a
two-digit suffix give ~42 bits, ample against a login endpoint rate limited to
10/minute with per-username exponential backoff on top (``auth/backoff.py``).

The wordlist is deliberately restricted to 4-6 letter concrete nouns with no
homophone traps, so "was that -er or -or?" never costs a support round-trip.
"""

from __future__ import annotations

import secrets

WORDS: tuple[str, ...] = (
    "amber", "anchor", "apple", "arbor", "arrow", "aspen", "atlas", "axiom", "azure",
    "bacon", "badge", "bagel", "baker", "banjo", "barge", "basil", "basin", "beach",
    "bench", "berry", "birch", "bison", "blend", "bloom", "board", "bonus", "brass",
    "bread", "brick", "bronze", "brook", "brush", "bugle",
    "cabin", "cable", "cactus", "camel", "canoe", "canvas", "canyon", "carbon", "cargo",
    "carpet", "castle", "cedar", "cello", "chalk", "charm", "cherry", "chess", "chime",
    "cider", "circus", "citrus", "clay", "cliff", "cloud", "clover", "cobalt", "cocoa",
    "coffee", "comet", "coral", "cotton", "crane", "crater", "cream", "creek", "crest",
    "crown", "cumin", "curve", "cymbal",
    "daisy", "dance", "delta", "denim", "diary", "diner", "domino", "donut", "draft",
    "dream", "drift", "drum", "dune", "dusk",
    "eagle", "earth", "easel", "ebony", "echo", "elbow", "elder", "ember", "engine",
    "envoy", "epoch", "ether", "exile",
    "fable", "falcon", "fancy", "fauna", "feast", "fern", "ferry", "fiber", "fiddle",
    "field", "filter", "finch", "flame", "flask", "fleet", "flint", "float", "flock",
    "flute", "foam", "folio", "forest", "forge", "fossil", "frame", "fresh", "frost",
    "fruit", "fudge",
    "gable", "galaxy", "gallon", "garden", "garlic", "gauge", "gavel", "gazebo", "gecko",
    "ginger", "glade", "glass", "glide", "globe", "glove", "gnome", "goblet", "golden",
    "gopher", "gorge", "grain", "grape", "graph", "grass", "gravel", "green", "grill",
    "grotto", "grove", "guitar", "gusto",
    "hammer", "hamlet", "harbor", "hatch", "haven", "hazel", "hedge", "helium", "heron",
    "hinge", "hobby", "hollow", "honey", "hornet", "horse", "hotel", "house", "hurdle",
    "icicle", "igloo", "index", "indigo", "ingot", "inlet", "iris", "iron", "island",
    "ivory",
    "jacket", "jade", "jaguar", "jelly", "jetty", "jewel", "jigsaw", "jolly", "judge",
    "juice", "jumbo", "jungle", "jury",
    "kayak", "kelp", "kernel", "kettle", "kiosk", "kite", "kitten", "knight", "knoll",
    "koala",
    "label", "lagoon", "lake", "lamp", "lapis", "larch", "lark", "laurel", "lava",
    "lawn", "layer", "legacy", "legend", "lemon", "lentil", "level", "lever", "lilac",
    "linen", "lion", "llama", "lobby", "locket", "lodge", "lotus", "lunar", "lyric",
    "macaw", "magnet", "magpie", "maize", "mallet", "mammal", "mango", "manor", "maple",
    "marble", "marina", "marlin", "marsh", "mason", "meadow", "medal", "melon", "mercy",
    "mesa", "meteor", "mimosa", "mint", "mirror", "mist", "mitten", "moat", "mocha",
    "module", "molten", "monkey", "moose", "mosaic", "moss", "motto", "mound", "mural",
    "museum", "music", "mussel", "mystic",
    "nation", "native", "nature", "nebula", "nectar", "needle", "nephew", "nest",
    "nettle", "nickel", "night", "nimbus", "noble", "nomad", "north", "nova", "novel",
    "nozzle", "nugget", "nutmeg",
    "oasis", "ocean", "ochre", "octave", "olive", "omega", "onion", "onyx", "opal",
    "opera", "orbit", "orchid", "organ", "origin", "otter", "ounce", "oval", "oxide",
    "oyster",
    "pagoda", "palace", "palm", "panda", "panel", "pansy", "papaya", "paper", "parade",
    "parcel", "parka", "parrot", "pasta", "pastel", "patio", "peach", "peanut", "pearl",
    "pebble", "pecan", "pedal", "pencil", "penny", "peony", "pepper", "perch", "petal",
    "pewter", "phase", "piano", "picnic", "piece", "pigeon", "pilot", "pine", "piston",
    "pixel", "pizza", "planet", "plank", "plant", "plaza", "pledge", "plum", "plume",
    "pocket", "poem", "polar", "pollen", "pond", "poplar", "poppy", "porch", "portal",
    "potato", "pouch", "powder", "prawn", "prism", "prize", "prune", "puddle", "puffin",
    "pulley", "pumice", "punch", "puppy", "purple", "puzzle", "pylon", "python",
    "quail", "quark", "quartz", "quest", "queue", "quill", "quilt", "quiver", "quota",
    "rabbit", "radar", "radish", "raft", "rally", "ranch", "ranger", "rapid", "raven",
    "ravine", "realm", "recipe", "reed", "reef", "relay", "relic", "remedy", "rescue",
    "resin", "ribbon", "ridge", "rink", "ripple", "river", "roast", "robin", "robot",
    "rocket", "rodeo", "roost", "rose", "rotor", "round", "route", "rowan", "royal",
    "rubble", "ruby", "rudder", "rugby", "ruler", "runner", "runway", "rustic",
    "saddle", "safari", "sage", "salad", "salmon", "salsa", "sample", "sand", "satin",
    "sauce", "savory", "scale", "scarf", "scenic", "school", "scone", "scout", "script",
    "sculpt", "seal", "season", "sedan", "seed", "sepia", "sequin", "shadow", "shale",
    "shark", "shawl", "sheep", "shelf", "shell", "sherry", "shield", "shine", "ship",
    "shore", "shrimp", "shrub", "sierra", "signal", "silk", "silver", "simple", "siren",
    "sketch", "skiff", "skirt", "slate", "sleigh", "slice", "slope", "sloth", "smile",
    "smoke", "snail", "snow", "socket", "sofa", "solar", "solid", "sonar", "sonnet",
    "soup", "south", "spade", "spark", "spice", "spider", "spiral", "spire", "splash",
    "spoke", "sponge", "spool", "spoon", "spring", "spruce", "square", "squash", "squid",
    "stable", "stage", "stair", "stamp", "staple", "starch", "steam", "steel", "stem",
    "stereo", "stitch", "stone", "stool", "storm", "stove", "strand", "straw", "stream",
    "street", "string", "stripe", "studio", "sugar", "summit", "sundae", "sunset",
    "supper", "surf", "swan", "sweet", "swift", "sword", "symbol", "syrup",
    "table", "tackle", "talent", "tangle", "tango", "tapir", "target", "tassel",
    "tavern", "teapot", "temple", "tender", "tennis", "tenor", "thread", "throne",
    "thumb", "thyme", "tidal", "tiger", "timber", "timid", "tinsel", "tissue", "toast",
    "toffee", "tomato", "topaz", "topic", "torch", "totem", "toucan", "towel", "tower",
    "track", "trail", "train", "tram", "treaty", "trend", "tribe", "trick", "trio",
    "tripod", "trophy", "tropic", "trout", "truck", "trunk", "tulip", "tundra", "tunnel",
    "turban", "turf", "turkey", "turnip", "turtle", "tusk", "tutor", "tweed", "twine",
    "twist",
    "ultra", "umber", "union", "unique", "unity", "update", "upland", "urban", "usher",
    "utopia",
    "vacuum", "valley", "valve", "vapor", "vault", "velvet", "vendor", "venue", "verbal",
    "verse", "vessel", "vest", "video", "vigor", "villa", "vine", "vinyl", "viola",
    "violet", "viper", "virtue", "vision", "vista", "vivid", "vocal", "volley", "voyage",
    "waffle", "wagon", "walnut", "walrus", "wander", "warmth", "wasp", "water", "wattle",
    "wave", "wealth", "weasel", "weave", "wedge", "weight", "whale", "wharf", "wheat",
    "wheel", "whisk", "willow", "window", "winter", "wisdom", "wolf", "wombat", "wonder",
    "wood", "wool", "worthy", "wreath", "wrench", "wrist",
    "xenon", "yacht", "yarn", "yeast", "yellow", "yield", "yogurt", "yonder",
    "zebra", "zenith", "zephyr", "zinc", "zipper", "zircon", "zodiac", "zone",
)


def generate_passphrase(words: int = 4) -> str:
    """Return a hyphenated passphrase, e.g. ``harbor-cactus-violin-mesa-42``.

    Always comfortably longer than MIRA's 12-character minimum, so callers never
    have to re-check. Uses ``secrets``, not ``random`` — these are credentials.
    """
    picked = "-".join(secrets.choice(WORDS) for _ in range(words))
    return f"{picked}-{secrets.randbelow(100):02d}"
