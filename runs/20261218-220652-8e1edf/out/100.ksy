meta:
  id: mit212_ecg
  endian: be
seq:
  - id: samples
    type: sample_pair
    repeat: eos
types:
  sample_pair:
    seq:
      - id: low_a
        type: u1
      - id: shared
        type: u1
      - id: low_b
        type: u1
    instances:
      value_a:
        value: low_a | ((shared & 0x0f) << 8)
      value_b:
        value: low_b | ((shared & 0xf0) << 4)
