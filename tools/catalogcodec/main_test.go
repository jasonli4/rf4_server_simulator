package main

import (
	"bytes"
	"rf4server/internal/proto"
	"rf4server/internal/wiregen"
	"testing"
)

func TestCatalogRoundtripAndTrailingData(t *testing.T) {
	b, err := proto.EncodeValue(proto.Args524(proto.StrVal("custom")), wiregen.Table())
	if err != nil {
		t.Fatal(err)
	}
	b = append(b, 0, 0, 0)
	j, err := convert("decode", b)
	if err != nil {
		t.Fatal(err)
	}
	got, err := convert("encode", j)
	if err != nil || !bytes.Equal(b, got) {
		t.Fatalf("roundtrip %v", err)
	}
	bad := append(append([]byte(nil), b...), 0x10)
	if _, err = convert("decode", bad); err == nil {
		t.Fatal("accepted nonzero trailing bytes")
	}
	if _, err = convert("encode", []byte(`{"Root":null,"Padding":0}`)); err == nil {
		t.Fatal("accepted absent root")
	}
}
