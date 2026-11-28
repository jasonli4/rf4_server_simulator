// catalogcodec preserves the typed catalog and its zero padding.
package main

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"rf4server/internal/proto"
	"rf4server/internal/wiregen"
)

type document struct {
	Root    *proto.Value
	Padding int
}

func convert(mode string, raw []byte) ([]byte, error) {
	switch mode {
	case "decode":
		v, n, err := proto.DecodeValue(raw, 0, wiregen.Table())
		if err != nil {
			return nil, err
		}
		if !bytes.Equal(raw[n:], make([]byte, len(raw)-n)) {
			return nil, errors.New("non-zero trailing data")
		}
		encoded, err := proto.EncodeValue(v, wiregen.Table())
		if err != nil {
			return nil, err
		}
		if !bytes.Equal(encoded, raw[:n]) {
			return nil, errors.New("catalog is not byte-exact round-trippable")
		}
		return json.Marshal(document{v, len(raw) - n})
	case "encode":
		var d document
		if err := json.Unmarshal(raw, &d); err != nil {
			return nil, err
		}
		if d.Root == nil || d.Padding < 0 || d.Padding > 64<<20 {
			return nil, errors.New("invalid catalog")
		}
		b, err := proto.EncodeValue(d.Root, wiregen.Table())
		if err != nil {
			return nil, err
		}
		return append(b, make([]byte, d.Padding)...), nil
	default:
		return nil, errors.New("expected decode or encode")
	}
}
func main() {
	if len(os.Args) != 4 {
		fmt.Fprintln(os.Stderr, "usage: catalogcodec decode|encode input output")
		os.Exit(2)
	}
	b, e := os.ReadFile(os.Args[2])
	if e == nil {
		b, e = convert(os.Args[1], b)
	}
	if e == nil {
		e = os.WriteFile(os.Args[3], b, 0600)
	}
	if e != nil {
		fmt.Fprintln(os.Stderr, e)
		os.Exit(1)
	}
}
