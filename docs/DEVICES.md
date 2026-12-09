# Virtual devices and the `name:` / `*crc:` alias pair

**English** · [Español](DEVICES.es.md)

A loader that wants a path out of RPF9 first has to know which archive to open. In this package that
decision is made by a table of **virtual devices** that the executable builds at boot, before it
mounts anything. Each device is registered under two entries: a plain-text prefix ending in a colon
(`platform:`, `common:`, `levels:`, `audio:`, …) and an **alias** whose name starts with the literal
`*crc:`. This page records what is known about that table, which parts are measured, which parts are
only consistent with the evidence, and the experiment that would settle the rest.

This is not a page about the RPF9 table of contents. The file-side TOC is encrypted and is
documented in `docs/RPF9.md` and `docs/TOC-RPF9.md`; the device table described here is built by the
title's own code and never appears inside a container.

## 1. Certainty labels used here

The vocabulary used in `docs/CONTAINERS-ETPF-EDUP-PSIN.md` (intro), plus one label that does not
exist there.

| label | meaning |
|---|---|
| **verified (bytes)** | measured on the retail package, with sample and offset named |
| **verified (code)** | read from the title's loader; the layout is what the code consumes |
| **observed (runtime)** | seen in the title's boot log; the transcript is **not** published here (see below) |
| **plausible** | consistent with the observations but not isolated by an experiment |
| **undetermined** | an experiment was attempted or is possible, and does not settle it |

`observed (runtime)` is deliberately weaker than `verified`. The boot log that shows the device
entries also enumerates the paths being mounted, so publishing it would publish the asset manifest
that `README.md` excludes. The counts and the naming pattern are quoted here because they are format
facts; the log itself is withheld, which means **no claim in this page can be reproduced from the
repository alone**. That is the honest cost of the observation and it is stated once, here, instead
of being repeated per row.

## 2. What a virtual device is

A device is a named resolution slot. A path in the payload has the shape

```
<prefix>:/<relative path>
```

and the prefix selects the device; the device decides container and offset. That shape is not new
here: `docs/NAMES.md` §2 recovers it from inflated bytes as the `scheme:/...` pattern, and
`docs/INDEX.md` §"What the names look like" lists three real instances of it (`pack:/...`,
`platform:/levels/...`, `common:/...`). What this page adds is the other half — that the same prefix
is also a row in a runtime registry, and that the row has a second spelling.

Three measured properties of the prefix vocabulary, all **verified (bytes)** by the paths recovered
in `docs/NAMES.md`, `docs/INDEX.md` and the 200-path sample in `raw/muestra-rutas-v2.txt`:

1. **The prefix is not the archive name.** `pack:/enter_front_lf.clip` and `pack:/biped_q5` were
   recovered from streams of the `anim` archive (`docs/NAMES.md` §3.4, §5). A device called `pack:`
   answers for bytes that live under `anim.rpf`.
2. **One prefix spans several archives and several prefixes coexist.** In the published sample,
   `pack:` appears with streams from `anim`, `story000` and `story000_restofworld`, and `platform:`
   with `common` and `levels`, while `docs/INDEX.md` counts 22 outer archives. The mapping prefix to
   archive is therefore not one to one.
3. **Not every recovered name carries a prefix.** The same sample contains bare relative names with
   no `scheme:/` at all. A device cannot be selected from those strings alone; the caller has to
   know which namespace it is asking in. That the engine resolves them by context rather than by a
   prefix is **plausible**, not measured.

A fourth property follows from the payload rather than from the index: **the prefix survives into the
payload**. Manifests and internal references are written with the prefix already attached
(`docs/NAMES.md` §3.2, `docs/INDEX.md`), so a port cannot strip it and treat it as part of the
filename. The ordering claim — that the device table must exist before those strings are resolved —
is **plausible** and is part of what §4 measures indirectly.

Which archive each prefix resolves to, per device, is **undetermined** from the published material.
Two cases are anchored by bytes: `pack:` reaches `anim` and `story000` (sample above), and `audio:`
reaches the audio archive, because `raw/firmas.txt` records an `audio:/sfx/...` string inside a zlib
stream of `audio.head.bin`. The rest of the mapping needs the registry read out, not inferred from
co-occurrence.

## 3. The alias: `*crc:<token>`

The boot log prints one line per registered device. Next to each plain-text entry there is a second
entry, and its name begins with `*crc:`:

```
<logical>       e.g. a prefix from the vocabulary above, terminated by a colon
*crc:<token>    one such entry per device, printed in the same registration block
```

Observed properties (**observed (runtime)**, all of them):

| property | observation |
|---|---|
| cardinality | one alias per device, no device printed with two aliases |
| placement | the alias is printed with its device, not in a separate block at the end |
| spelling | the name starts with the four characters `*`, `c`, `r`, `c`, then a colon |
| payload | `<token>` is opaque: it carries no substring of the logical name that is visible in the log |
| effect of absence | removing the aliases changes the boot outcome (§4) |

**How `<token>` is computed is undetermined, and this page does not guess it.** Three readings fit
the observations, and each one has a different falsification test:

| # | reading | what it predicts | what refutes it |
|---|---|---|---|
| R1 | the token is a hash of the logical name | recomputing a known string hash over the prefix reproduces the token; changing the token breaks the mount | a token that no candidate string reproduces; a valid boot with an arbitrary token |
| R2 | the token is a hash of the mount target (archive or directory) | two devices pointed at the same target would share a token; the token changes when the target changes | two devices on one target with different tokens; or a token that ignores a target change |
| R3 | the token is an opaque slot id, not derived from anything | any distinct value works, only presence and uniqueness matter | a boot that succeeds with a duplicated token |

There is one piece of negative evidence worth recording: the label says `crc`, and the hash this
repository has measured in the format — the 32-bit RAGE fold in
`docs/CONTAINERS-ETPF-EDUP-PSIN.md` §5, **verified (code)** — is not a CRC. It is a multiply, shift
and fold per byte. If the label is literal, the alias is *not* that fold, and R1 would have to use a
CRC variant that nothing in this repository has measured. If the label is only a name the developers
chose, R1 stays open. Nothing published here distinguishes the two cases.

## 4. Why a mount needs both

The behavioural evidence is short and comes from the same runtime observation:

- with only the plain-text entries registered, the title does **not** finish building its content
  table and stops on an assert or an access violation early in startup;
- with the `*crc:` aliases also registered, the table completes and the package mounts.

That is a strong statement about **necessity** and a weak one about **mechanism**. Necessity is
observed directly: the same build, the same package, the only change being the alias rows. Mechanism
is not: the failure signature (an assert before the mount loop completes) is compatible with all
three readings below.

| # | mechanism | status |
|---|---|---|
| M1 | two consumers, two lookup styles: manifests and scripts ask by plain-text prefix, an internal table asks by key, and only the alias row satisfies the keyed lookup | **plausible**. Fits the "both are needed" result; requires that the keyed consumer runs during table build |
| M2 | the registry is iterated in pairs, and the table builder consumes one root node per registered name; an unpaired device leaves the walk with a dangling root | **plausible**. Also fits; predicts a different assert site than M1 |
| M3 | the alias is the namespace root that the table hangs entries from, so a device without an alias has no attachment point | **plausible**, weakest of the three: it does not explain why the plain-text name is needed as well |

The mechanism matters for a port because M1 and M3 imply the token value is consulted, while M2 and
R3 imply only presence matters. The experiments in §6 separate them, and none of them has been run
yet.

## 5. Relation to the content table and to the TOC

Two different tables share the word "table of contents" in this repository, and the device registry
touches only one of them.

| table | where it lives | what this page says |
|---|---|---|
| RPF9 TOC, per container | encrypted region `[0x40..w04)` of every archive (`docs/TOC-RPF9.md`) | nothing. Not read here; the key is not available |
| content table, per boot | built in memory by the title | the device registry is an input to it (§4) |

The content table is filled from the containers. The mount set reported for this build names eleven
archives (`common`, `data`, `packs`, `levels`, `script`, `textures`, `anim`, `audio`, `navmeshes`,
`movies`, `appdata0`), and every one of them already appears in `docs/INDEX.md`, ten of them in its
per-container table. The count printed when the table completes is reported as 2,523 entries
(**observed (runtime)**; no transcript in `raw/`, see §1).

What follows from that, split by how much the evidence carries:

- **Observed:** completion of the table depends on the device registry being complete; the failure
  mode when it is not is an early assert or access violation, i.e. the table never finishes.
- **Plausible:** each registered device contributes a root or namespace whose contents are the
  entries reachable through it, so the printed count is a sum over devices, and a missing device
  leaves one root short — which is exactly the kind of invariant an assert would guard.
- **Undetermined:** whether 2,523 counts containers, top-level entries, or every entry including
  nested ones; whether registering one more device changes the number; whether the `*crc:` alias
  contributes an entry of its own or only a lookup key. The diff experiment in §6 answers all three.

One consequence for a port is already firm: the device table is **not** in the container. It is
constructed by the executable. That is why this repository can publish the table's shape at all —
it is runtime structure, not payload — and it is also why the file-side TOC documentation does not
mention it.

## 6. Experiments that settle the open points

Ordered by cost. E1 and E2 need only the ability to run the title; E3 and E4 need the boot log.

| # | experiment | settles | reading of the outcome |
|---|---|---|---|
| E1 | keep every row, replace one alias token with an arbitrary distinct value | R1, R3, M1, M3 | boot unchanged: value not consulted (R3, M2). Boot fails: value is consulted, and R1 or R2 becomes the live reading |
| E2 | two runs: device A with logical entry only, device B with alias only | M1, M2, M3 | which device fails first, and at which assert, separates the two consumers |
| E3 | recompute a candidate string hash over each logical name (with and without the trailing colon, original and lower case) and compare with the token | R1 | a hit identifies the algorithm; a systematic miss over all devices retires R1 |
| E4 | check the token width across all devices | R1, and the width open point of `docs/CONTAINERS-ETPF-EDUP-PSIN.md` §5 | tokens never above 32 bits: consistent with a 32-bit hash; wider: consistent with the 64-bit key variant that document leaves open |
| E5 | boot with the full registry and with one device removed, and diff the reported entry count | §5 undetermined row | the count's unit falls out of the difference |

E3 has a caveat that must be stated before it is attempted: the verified fold is case-sensitive and
its input normalisation is **undetermined** (`docs/CONTAINERS-ETPF-EDUP-PSIN.md` §5). A miss on
`common` does not retire R1 until `common:`, `COMMON`, and the separator-normalised forms have all
been tried, and the report has to say which forms were tried.

## 7. Hypotheses

| ID | hypothesis | prediction | test | result |
|---|---|---|---|---|
| H1 | a device is registered under both a plain-text prefix and a `*crc:` alias | every device in the log has exactly two rows | boot log | **observed (runtime)** |
| H2 | both rows are required for the content table to complete | removing the aliases stops the build | boot without aliases | **observed (runtime)**; the necessity holds, the mechanism does not |
| H3 | the alias token is the 32-bit RAGE fold of the logical name | recomputation reproduces the token for all devices | E3 | **undetermined**; the label says `crc` and that fold is not a CRC |
| H4 | the alias token is derived from the mount target, not the name | devices sharing a target share a token | compare tokens per target | **undetermined** |
| H5 | only presence and uniqueness of the token matter | an arbitrary distinct token still boots | E1 | **undetermined** |
| H6 | the content table count is a sum over registered devices | removing one device lowers the count | E5 | **undetermined** |

## 8. Limits

- **No transcript in `raw/`.** Every runtime claim here rests on a log that is not published, for
  the reason in §1. The repository rule ("every number needs its transcript") is respected by
  labelling the claims instead of promoting them.
- **No token values published.** They are short and they key a registry; publishing them would add
  nothing to a port (which has to compute its own) and would remove the only clean way to test R1.
- **One build, one package.** The device list is a property of this build. Another build can register
  more devices, fewer, or different prefixes; nothing here claims a stable list.
- **The mapping prefix to archive is not measured.** §2 states what is known: the prefix is not the
  archive name. The full mapping needs the registry read out, not inferred from co-occurrence.
- **No CRC was measured anywhere in this repository.** The word appears only in the alias label.

## Related documents

| document | relation |
|---|---|
| `docs/NAMES.md` | how the `scheme:/...` paths that name a device are recovered, and with what confidence |
| `docs/INDEX.md` | the 22 containers, the per-container counts, and the three real prefix shapes |
| `docs/TOC-RPF9.md` | the encrypted file-side TOC, which is a different table from the one here |
| `docs/CONTAINERS-ETPF-EDUP-PSIN.md` | the 32-bit string hash used as a key by `ETPF`/`EDUP`/`PSIN`, and its width open point |
| `docs/RESOLVER.md` | path to bytes once a device has already decided which container to read |
