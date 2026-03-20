// Yapily Open Banking Platform — Health Check CLI Tool (Go)
// Checks EKS cluster health, RDS connectivity, API endpoint availability,
// and bank connection pool status. Outputs a structured report.
//
// Build: go build -o platform_health platform_health.go
// Run:   ./platform_health --env staging --region eu-west-2

package main

import (
	"context"
	"database/sql"
	"encoding/json"
	"flag"
	"fmt"
	"net/http"
	"os"
	"os/exec"
	"strings"
	"time"

	_ "github.com/lib/pq"
)

type CheckResult struct {
	Name    string        `json:"name"`
	Status  string        `json:"status"` // OK, WARNING, CRITICAL
	Message string        `json:"message"`
	Latency time.Duration `json:"latency_ms"`
}

type HealthReport struct {
	Timestamp   string        `json:"timestamp"`
	Environment string        `json:"environment"`
	OverallOK   bool          `json:"overall_ok"`
	Checks      []CheckResult `json:"checks"`
}

func checkAPI(url string) CheckResult {
	start := time.Now()
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()

	req, _ := http.NewRequestWithContext(ctx, "GET", url, nil)
	resp, err := http.DefaultClient.Do(req)
	latency := time.Since(start)

	if err != nil {
		return CheckResult{"API Health", "CRITICAL", fmt.Sprintf("unreachable: %v", err), latency / time.Millisecond}
	}
	defer resp.Body.Close()

	status := "OK"
	msg := fmt.Sprintf("HTTP %d in %dms", resp.StatusCode, latency/time.Millisecond)
	if resp.StatusCode >= 500 {
		status = "CRITICAL"
	} else if resp.StatusCode >= 400 || latency > 500*time.Millisecond {
		status = "WARNING"
	}
	return CheckResult{"API Health", status, msg, latency / time.Millisecond}
}

func checkDatabase(dsn string) CheckResult {
	start := time.Now()

	db, err := sql.Open("postgres", dsn)
	if err != nil {
		return CheckResult{"Database", "CRITICAL", fmt.Sprintf("connect failed: %v", err), 0}
	}
	defer db.Close()

	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()

	var activeConn, maxConn int
	err = db.QueryRowContext(ctx,
		"SELECT count(*) as active, (SELECT setting::int FROM pg_settings WHERE name='max_connections') FROM pg_stat_activity WHERE state = 'active'",
	).Scan(&activeConn, &maxConn)
	latency := time.Since(start)

	if err != nil {
		return CheckResult{"Database", "CRITICAL", fmt.Sprintf("query failed: %v", err), latency / time.Millisecond}
	}

	utilPct := float64(activeConn) / float64(maxConn) * 100
	status := "OK"
	msg := fmt.Sprintf("active=%d/%d (%.1f%%) latency=%dms", activeConn, maxConn, utilPct, latency/time.Millisecond)
	if utilPct > 90 {
		status = "CRITICAL"
	} else if utilPct > 75 || latency > 100*time.Millisecond {
		status = "WARNING"
	}
	return CheckResult{"Database", status, msg, latency / time.Millisecond}
}

func checkEKS(clusterName, region string) CheckResult {
	start := time.Now()

	cmd := exec.Command("kubectl", "get", "nodes", "-o", "json")
	out, err := cmd.Output()
	latency := time.Since(start)

	if err != nil {
		return CheckResult{"EKS Nodes", "CRITICAL", fmt.Sprintf("kubectl failed: %v", err), latency / time.Millisecond}
	}

	var result struct {
		Items []struct {
			Status struct {
				Conditions []struct {
					Type   string `json:"type"`
					Status string `json:"status"`
				} `json:"conditions"`
			} `json:"status"`
		} `json:"items"`
	}

	if err := json.Unmarshal(out, &result); err != nil {
		return CheckResult{"EKS Nodes", "WARNING", "could not parse node list", latency / time.Millisecond}
	}

	total, ready := len(result.Items), 0
	for _, node := range result.Items {
		for _, cond := range node.Status.Conditions {
			if cond.Type == "Ready" && cond.Status == "True" {
				ready++
			}
		}
	}

	status := "OK"
	msg := fmt.Sprintf("%d/%d nodes Ready", ready, total)
	if ready == 0 {
		status = "CRITICAL"
	} else if ready < total {
		status = "WARNING"
	}
	return CheckResult{"EKS Nodes", status, msg, latency / time.Millisecond}
}

func checkBankConnectivity(yapily_api_url string) CheckResult {
	// Check that Yapily can reach its bank connection pool endpoint
	start := time.Now()
	url := strings.TrimRight(yapily_api_url, "/") + "/institutions"
	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()

	req, _ := http.NewRequestWithContext(ctx, "GET", url, nil)
	req.Header.Set("Authorization", "Bearer health-check-token")
	resp, err := http.DefaultClient.Do(req)
	latency := time.Since(start)

	if err != nil {
		return CheckResult{"Bank Connectivity", "WARNING", fmt.Sprintf("institutions endpoint unreachable: %v", err), latency / time.Millisecond}
	}
	defer resp.Body.Close()

	msg := fmt.Sprintf("institutions endpoint HTTP %d in %dms", resp.StatusCode, latency/time.Millisecond)
	status := "OK"
	if resp.StatusCode >= 500 {
		status = "CRITICAL"
	} else if resp.StatusCode == 401 || resp.StatusCode == 403 {
		// Expected for health-check token — just verifying connectivity
		status = "OK"
		msg += " (auth error expected for health-check token — connectivity OK)"
	}
	return CheckResult{"Bank Connectivity", status, msg, latency / time.Millisecond}
}

func main() {
	env        := flag.String("env", "staging", "Environment (staging, prod)")
	region     := flag.String("region", "eu-west-2", "AWS region")
	cluster    := flag.String("cluster", "", "EKS cluster name")
	apiURL     := flag.String("api-url", "http://localhost:8080", "Yapily API URL")
	dbDSN      := flag.String("db-dsn", "", "PostgreSQL DSN (optional)")
	outputJSON := flag.Bool("json", false, "Output JSON")
	flag.Parse()

	report := HealthReport{
		Timestamp:   time.Now().UTC().Format(time.RFC3339),
		Environment: *env,
		OverallOK:   true,
	}

	// API health
	report.Checks = append(report.Checks, checkAPI(*apiURL+"/health"))

	// Bank connectivity
	report.Checks = append(report.Checks, checkBankConnectivity(*apiURL))

	// EKS nodes
	if *cluster != "" {
		report.Checks = append(report.Checks, checkEKS(*cluster, *region))
	}

	// Database
	if *dbDSN != "" {
		report.Checks = append(report.Checks, checkDatabase(*dbDSN))
	}

	// Determine overall status
	for _, c := range report.Checks {
		if c.Status == "CRITICAL" {
			report.OverallOK = false
		}
	}

	if *outputJSON {
		enc := json.NewEncoder(os.Stdout)
		enc.SetIndent("", "  ")
		enc.Encode(report)
	} else {
		fmt.Printf("=== Yapily Platform Health — %s (%s) ===\n", *env, report.Timestamp)
		for _, c := range report.Checks {
			icon := "✓"
			if c.Status == "WARNING"  { icon = "⚠" }
			if c.Status == "CRITICAL" { icon = "✗" }
			fmt.Printf("  %s [%-8s] %-20s %s\n", icon, c.Status, c.Name, c.Message)
		}
		if report.OverallOK {
			fmt.Println("\nOverall: OK")
		} else {
			fmt.Println("\nOverall: DEGRADED — check CRITICAL items above")
			os.Exit(1)
		}
	}
}
