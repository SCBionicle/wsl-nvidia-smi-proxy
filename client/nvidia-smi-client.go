package main

import (
	"bufio"
	"encoding/json"
	"fmt"
	"net"
	"os"
)

const sockPath = "/run/nvidia-smi-proxy/proxy.sock"

type Response struct {
	Code   int    `json:"code"`
	Stdout string `json:"stdout"`
	Stderr string `json:"stderr"`
}

func main() {
	conn, err := net.Dial("unix", sockPath)
	if err != nil {
		fmt.Fprintf(os.Stderr, "nvidia-smi-proxy dial failed: %v\n", err)
		os.Exit(1)
	}
	defer conn.Close()

	req, err := json.Marshal(os.Args[1:])
	if err != nil {
		fmt.Fprintf(os.Stderr, "nvidia-smi-proxy encode failed: %v\n", err)
		os.Exit(1)
	}
	if _, err := conn.Write(append(req, '\n')); err != nil {
		fmt.Fprintf(os.Stderr, "nvidia-smi-proxy write failed: %v\n", err)
		os.Exit(1)
	}

	line, err := bufio.NewReader(conn).ReadBytes('\n')
	if err != nil {
		fmt.Fprintf(os.Stderr, "nvidia-smi-proxy read failed: %v\n", err)
		os.Exit(1)
	}

	var resp Response
	if err := json.Unmarshal(line, &resp); err != nil {
		fmt.Fprintf(os.Stderr, "nvidia-smi-proxy decode failed: %v\n", err)
		os.Exit(1)
	}

	os.Stdout.WriteString(resp.Stdout)
	os.Stderr.WriteString(resp.Stderr)
	os.Exit(resp.Code)
}
