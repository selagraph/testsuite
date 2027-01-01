# Interoperability fixtures — provenance

The fixtures in this directory are carried from the reference engine's
interoperability test fixtures (`selagraph/selagraph-rs`, tag
`selagraph-v0.0.21`, `selagraph/tests/fixtures/interop/`, MIT licence,
Ribose Inc.):

| Fixture | Source file | Surface |
|---|---|---|
| `sample.niso-sts` | `sample.niso-sts.xml` | NISO STS 1.2 |
| `sample.jats` | `sample.jats.xml` | JATS 1.4 |
| `sample.dita` | `sample.dita.xml` | DITA 1.3 topic |
| `sample.dita-map.dita` | `sample.dita-map.xml` | DITA 1.3 map |
| `sample.s1000d` | `sample.s1000d.xml` | S1000D Issue 6 data module |
| `sample.brex.s1000d` | `sample.brex.xml` | S1000D BREX |
| `sample.iirds` | `sample.iirds.ttl` | iiRDS 1.3 RDF package metadata |
| `sample.aas` | `sample.aas.json` | AAS JSON (IDTA 02004) |
| `rice.linkml` | `rice.linkml.yaml` | LinkML schema |
| `sample.shacl` | `sample.shacl.ttl` | SHACL 1.2 shapes graph |
| `sample.owl` | `sample.owl.ttl` | OWL 2 ontology in Turtle |
| `sample.xliff` | `sample.xliff` | XLIFF 2.2 |

The files are unchanged in content. Only the file names differ: the engine's
`include` resolves a document surface by the file extension
(`Surface::from_extension`), which takes a single suffix, so the compound
extensions (`.jats.xml`, `.iirds.ttl`, `.linkml.yaml`, …) are written as the
single surface extension (`jats`, `niso-sts`, `dita`, `s1000d`, `iirds`,
`aas`, `linkml`, `shacl`, `owl`, `xliff`) that the surface names.

The samples are real-format samples authored for the engine's adapter tests
(namespaces, element and attribute shapes, Turtle prefixes, IDTA AAS JSON
environment, LinkML YAML, XLIFF 2.2). They are not third-party documents.
