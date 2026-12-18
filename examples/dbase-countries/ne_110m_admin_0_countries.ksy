meta:
  id: dbf_table
  endian: le
  encoding: ISO-8859-1
seq:
  - id: version
    type: u1
  - id: last_update
    type: u1
  - id: last_update2
    type: u1
  - id: last_update3
    type: u1
  - id: record_count
    type: u4
  - id: header_length
    type: u2
  - id: record_length
    type: u2
  - id: reserved
    size: 20
  - id: field_descriptors
    type: field_descriptor_list
    size: _root.header_length - 33
  - id: header_terminator
    type: u1
  - id: records
    type: record
    repeat: expr
    repeat-expr: record_count
  - id: eof_marker
    type: u1
    if: _io.pos < _io.size
types:
  field_descriptor_list:
    seq:
      - id: descriptors
        type: field_descriptor
        repeat: eos
  field_descriptor:
    seq:
      - id: name
        type: str
        size: 11
        encoding: ISO-8859-1
      - id: field_type
        type: u1
      - id: data_address
        type: u4
      - id: field_length
        type: u1
      - id: decimal_count
        type: u1
      - id: reserved
        size: 14
  record:
    seq:
      - id: deletion_flag
        type: u1
      - id: fields
        type: str
        size: _root.record_length - 1
        encoding: ISO-8859-1
