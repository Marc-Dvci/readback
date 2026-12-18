meta:
  id: holter_ecg_packed12
  endian: le
  title: Two-lead Holter ECG, packed 12-bit samples at 360 Hz
  file-extension: dat
seq:
  - id: samples
    type: sample_pair
    repeat: eos
types:
  sample_pair:
    seq:
      - id: b0
        type: u1
      - id: b1
        type: u1
      - id: b2
        type: u1
    instances:
      lead1:
        # low byte b0 + low nibble of b1
        value: (b1 & 0x0f) * 256 + b0
      lead2:
        # high nibble of b1 shifted up + b2
        value: (b1 >> 4) * 256 + b2
