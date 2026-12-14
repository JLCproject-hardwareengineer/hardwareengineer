// Evolution: gene pool, population, fitness, selection, crossover, mutation.
package main

import (
	"math/rand"
	"sort"
)

// Gene pool
var genePool = map[string][]string{
	"gene_polarity": {
		"Buck续流二极管K接SW/A接GND; Boost相反; 电解电容正极接电源/负极接GND; 三极管NPN/PNP标注; 基极串限流电阻",
		"极性铁律：二极管阴极K必须接开关节点SW，阳极A必须接GND；Boost电路相反；电解电容+接电源/-接GND；三极管必须标注NPN/PNP且基极串电阻",
		"二极管A/K不可接反：Buck的K接SW/A接GND，Boost的A接SW/K接VOUT；电容+接电源/-接GND；三极管E/C/B必须标注且基极限流",
	},
	"gene_workflow": {
		"需求解析→知识检索→拓扑生成→ERC审查→仿真验证→自我修正→最终输出",
		"先reason再设计：需求分析→约束验证→选积木→画网表→ERC→红蓝对抗→输出",
		"需求解析→数据手册检索→网表生成→强制ERC→SPICE仿真→修正循环(最多5次)→BOM+警告输出",
	},
	"gene_tool_usage": {
		"Datasheet_Search→ERC_Checker→SPICE_Simulator→EDA_Library_Query; 每个IC电源脚必须有0.1uF去耦",
		"ERC_Checker→Datasheet_Search→SPICE_Simulator; 先查短路再查引脚定义; 去耦强制0.1uF",
		"EDA_Library_Query→Datasheet_Search→ERC_Checker→SPICE_Simulator; 先确认可采购再查手册; 去耦0.1uF强制",
	},
	"gene_debug": {
		"红蓝对抗3轮: 蓝方输出网表→红方穷举攻击(短路/反接/超限/缺去耦)→修正→循环直到红方找不到错误",
		"红蓝对抗5轮: 蓝方设计→红方攻击(短路/反接/去耦/限流/封装)→修正→重跑全部检查; 外层5轮内必须收敛",
		"自我修正: ERC报错→分析原因→修改网表→重跑ERC→循环最多5次; 踩坑经验存入记忆库",
	},
}

// Individual is a population member.
type Individual struct {
	ID       string            `json:"id"`
	Genes    map[string]string `json:"genes"`
	Fitness  float64           `json:"fitness"`
}

// EvolveResult holds evolution output.
type EvolveResult struct {
	OK            bool         `json:"ok"`
	Generations   int          `json:"generations"`
	BestFitness   float64      `json:"bestFitness"`
	BestIndividual *Individual `json:"bestIndividual"`
	History       []EvoGen     `json:"history"`
	Termination   string       `json:"termination"`
}

type EvoGen struct {
	Gen            int     `json:"gen"`
	BestFitness    float64 `json:"bestFitness"`
	AvgFitness     float64 `json:"avgFitness"`
	NoImprovement  int     `json:"noImprovement"`
}

func initPopulation(size int, seed int64) []Individual {
	rng := rand.New(rand.NewSource(seed))
	pop := make([]Individual, size)
	for i := 0; i < size; i++ {
		genes := map[string]string{}
		for geneName, variants := range genePool {
			genes[geneName] = variants[rng.Intn(len(variants))]
		}
		pop[i] = Individual{ID: idStr(i), Genes: genes}
	}
	return pop
}

func evaluateFitness(ind Individual) float64 {
	names := listCircuits()
	tasks := 3
	ercPass := 0
	funcPass := 0
	for i := 0; i < tasks && i < len(names); i++ {
		circuit, ok := getCircuit(names[i])
		if !ok {
			continue
		}
		erc := ercCheck(circuit)
		if erc.OK {
			ercPass++
		}
		review := runRedBlue(circuit, 3)
		if review.OK {
			funcPass++
		}
	}
	total := float64(tasks)
	fitness := 0.4*float64(ercPass)/total + 0.2*float64(funcPass)/total + 0.1*float64(funcPass)/total
	if ind.Genes["gene_polarity"] == "" {
		fitness = 0
	}
	return fitness
}

func tournamentSelect(pop []Individual, k int, rng *rand.Rand) Individual {
	best := pop[rng.Intn(len(pop))]
	for i := 1; i < k && i < len(pop); i++ {
		c := pop[rng.Intn(len(pop))]
		if c.Fitness > best.Fitness {
			best = c
		}
	}
	return best
}

func crossover(p1, p2 Individual, rng *rand.Rand) Individual {
	child := Individual{ID: "CHILD_" + idStr(rng.Intn(9999)), Genes: map[string]string{}}
	for geneName := range genePool {
		if rng.Float64() < 0.5 {
			child.Genes[geneName] = p1.Genes[geneName]
		} else {
			child.Genes[geneName] = p2.Genes[geneName]
		}
	}
	return child
}

func mutate(ind Individual, rate float64, rng *rand.Rand) Individual {
	child := Individual{ID: "MUT_" + idStr(rng.Intn(99999)), Genes: map[string]string{}}
	for k, v := range ind.Genes {
		child.Genes[k] = v
	}
	for _, geneName := range []string{"gene_debug", "gene_workflow", "gene_tool_usage"} {
		if rng.Float64() < rate {
			variants := genePool[geneName]
			child.Genes[geneName] = variants[rng.Intn(len(variants))]
		}
	}
	return child
}

func evolve(pop []Individual, generations int, seed int64) EvolveResult {
	rng := rand.New(rand.NewSource(seed))
	bestFitness := 0.0
	var bestIndividual *Individual
	var history []EvoGen
	noImprovement := 0

	for gen := 1; gen <= generations; gen++ {
		for i := range pop {
			pop[i].Fitness = evaluateFitness(pop[i])
		}

		// Find best
		sort.Slice(pop, func(i, j int) bool { return pop[i].Fitness > pop[j].Fitness })
		if pop[0].Fitness > bestFitness {
			bestFitness = pop[0].Fitness
			bp := pop[0]
			bestIndividual = &bp
			noImprovement = 0
		} else {
			noImprovement++
		}

		history = append(history, EvoGen{
			Gen:           gen,
			BestFitness:   bestFitness,
			AvgFitness:    avgFitness(pop),
			NoImprovement: noImprovement,
		})

		if noImprovement >= 50 {
			break
		}

		// Selection + crossover + mutation + replacement
		newPop := make([]Individual, len(pop))
		for i := range newPop {
			p1 := tournamentSelect(pop, 3, rng)
			p2 := tournamentSelect(pop, 3, rng)
			child := crossover(p1, p2, rng)
			child = mutate(child, 0.3, rng)
			child.Fitness = evaluateFitness(child)
			newPop[i] = child
		}
		pop = newPop
	}

	return EvolveResult{
		OK:            true,
		Generations:   len(history),
		BestFitness:   bestFitness,
		BestIndividual: bestIndividual,
		History:       history,
		Termination:   termStr(noImprovement >= 50, generations),
	}
}

func avgFitness(pop []Individual) float64 {
	if len(pop) == 0 {
		return 0
	}
	sum := 0.0
	for _, p := range pop {
		sum += p.Fitness
	}
	return sum / float64(len(pop))
}

func idStr(n int) string {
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

func termStr(noImp bool, gens int) string {
	if noImp {
		return "no_improvement"
	}
	return "max_generations"
}
