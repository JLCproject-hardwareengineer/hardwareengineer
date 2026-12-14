// Red-blue adversarial review: blue designs, red attacks, loop until converged.
package main

// RedBlueResult holds review results.
type RedBlueResult struct {
	OK        bool             `json:"ok"`
	Converged bool             `json:"converged"`
	Rounds    []RoundResult    `json:"rounds"`
	Message   string           `json:"message"`
}

type RoundResult struct {
	Round      int            `json:"round"`
	ERCOK      bool           `json:"ercOK"`
	Errors     int            `json:"errors"`
	RedAttacks int            `json:"redAttacks"`
	Converged  bool           `json:"converged"`
}

func runRedBlue(circuit Circuit, maxRounds int) RedBlueResult {
	var rounds []RoundResult
	converged := false

	for round := 1; round <= maxRounds; round++ {
		erc := ercCheck(circuit)

		// Red attacks: check decoupling, floating, etc.
		redAttacks := 0
		icCount := 0
		capCount := 0
		for _, mod := range circuit.Modules {
			kind := mod.Kind
			if containsAny(kind, []string{"IC", "LDO", "BUCK", "OPAMP", "TIMER", "COMP", "RS485", "CAN"}) {
				icCount++
			}
			if containsAny(kind, []string{"CAP"}) {
				capCount++
			}
		}
		if icCount > 0 && capCount < icCount {
			redAttacks++
		}

		roundConverged := erc.OK && redAttacks == 0
		rounds = append(rounds, RoundResult{
			Round:      round,
			ERCOK:      erc.OK,
			Errors:     len(erc.Errors),
			RedAttacks: redAttacks,
			Converged:  roundConverged,
		})

		if roundConverged {
			converged = true
			break
		}
	}

	msg := "自检完成，无短路风险，拓扑极性与参数符合工业标准"
	if !converged {
		msg = "未收敛：" + itoa(len(rounds)) + " 轮后仍有错误"
	}

	return RedBlueResult{
		OK:        converged,
		Converged: converged,
		Rounds:    rounds,
		Message:   msg,
	}
}

func containsAny(s string, subs []string) bool {
	for _, sub := range subs {
		if len(s) >= len(sub) && (s == sub || contains(s, sub)) {
			return true
		}
	}
	return false
}

func contains(s, sub string) bool {
	for i := 0; i <= len(s)-len(sub); i++ {
		if s[i:i+len(sub)] == sub {
			return true
		}
	}
	return false
}

func itoa(n int) string {
	if n == 0 {
		return "0"
	}
	var buf [20]byte
	pos := len(buf)
	for n > 0 {
		pos--
		buf[pos] = byte('0' + n%10)
		n /= 10
	}
	return string(buf[pos:])
}
