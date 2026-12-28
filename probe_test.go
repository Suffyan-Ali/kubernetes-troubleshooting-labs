package main

import (
	"net/http/httptest"
	"testing"
)

func TestRoutes(t *testing.T) {
	server := httptest.NewServer(handler("demo-a"))
	defer server.Close()
	for path, value := range map[string]string{"/ready": "ready\n", "/identity": "demo-a\n", "/wrong": ""} {
		t.Run(path, func(t *testing.T) {
			got, err := request(server.URL + path)
			if got != value || (err != nil) != (value == "") {
				t.Fatalf("got %q, error %v", got, err)
			}
		})
	}
}
