package m5evidence

import (
	"encoding/json"
	"fmt"
	"testing"
)

// intList refuses a json.Number that is no decimal integer (kills 6aee1e9f nil-error-branch; only by a direct call: ParsePolicy's
// decodeObject never hands intList such a number).
func TestEqrevBIntListRefusesANonInteger(t *testing.T) {
	if _, err := intList([]any{json.Number("x")}); err == nil {
		t.Fatal("intList accepted json.Number(\"x\")")
	}
}

// Sscanf of "" with %d errors: the fact the !ok mutants of intList and stepDeleteExecution rest on.
func TestEqrevBSscanfOfEmptyErrors(t *testing.T) {
	var i int
	if _, err := fmt.Sscanf("", "%d", &i); err == nil {
		t.Fatal("Sscanf(\"\") did not error")
	}
	if _, err := intList([]any{"7"}); err == nil {
		t.Fatal("intList accepted a string")
	}
}
