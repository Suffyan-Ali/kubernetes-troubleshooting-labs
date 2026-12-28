// A small, shell-free, non-root workload and in-cluster HTTP client.
package main

import (
	"fmt"
	"io"
	"log"
	"net/http"
	"os"
	"runtime"
	"time"
)

func handler(name string) http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("GET /ready", func(w http.ResponseWriter, _ *http.Request) { fmt.Fprintln(w, "ready") })
	mux.HandleFunc("GET /identity", func(w http.ResponseWriter, _ *http.Request) { fmt.Fprintln(w, name) })
	return mux
}

func request(addr string) (string, error) {
	resp, err := (&http.Client{Timeout: 3 * time.Second}).Get(addr)
	if err != nil {
		return "", err
	}
	defer resp.Body.Close()
	if resp.StatusCode != 200 {
		return "", fmt.Errorf("HTTP %d", resp.StatusCode)
	}
	body, err := io.ReadAll(io.LimitReader(resp.Body, 128))
	return string(body), err
}

func main() {
	mode := "serve"
	if len(os.Args) > 1 {
		mode = os.Args[1]
	}
	var allocation []byte
	switch mode {
	case "check":
		body, err := request(os.Getenv("CHECK_URL"))
		if err != nil {
			log.Fatal(err)
		}
		fmt.Print(body)
		return
	case "validate":
		log.Print("configuration accepted")
		return
	case "invalid":
		log.Print("invalid configuration: missing region")
		os.Exit(42)
	case "allocate":
		allocation = make([]byte, 48<<20)
		for i := 0; i < len(allocation); i += 4096 {
			allocation[i] = 1
		}
	case "write":
		if err := os.WriteFile("/tmp/status", []byte("ok"), 0600); err != nil {
			log.Fatal(err)
		}
	case "serve":
	default:
		log.Fatal("unknown mode")
	}
	name, err := os.Hostname()
	if err != nil {
		log.Fatal(err)
	}
	server := &http.Server{Addr: ":8080", Handler: handler(name), ReadHeaderTimeout: 3 * time.Second}
	log.Println("listening on :8080", name)
	err = server.ListenAndServe()
	runtime.KeepAlive(allocation)
	log.Fatal(err)
}
