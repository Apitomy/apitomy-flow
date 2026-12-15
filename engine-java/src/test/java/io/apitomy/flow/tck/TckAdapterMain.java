package io.apitomy.flow.tck;

import java.io.BufferedReader;
import java.io.BufferedWriter;
import java.io.FileOutputStream;
import java.io.FileDescriptor;
import java.io.IOException;
import java.io.InputStreamReader;
import java.io.OutputStreamWriter;
import java.io.Writer;
import java.nio.charset.StandardCharsets;

/**
 * Entry point of the Java TCK adapter. The real stdout carries only protocol lines; {@code System.out} is
 * redirected to stderr so engine or library logging cannot corrupt the stream.
 */
public final class TckAdapterMain {

    private TckAdapterMain() {
    }

    /**
     * Reads protocol requests from stdin and writes responses to stdout until end of input.
     *
     * @param args ignored
     * @throws IOException when the protocol streams fail
     */
    public static void main(String[] args) throws IOException {
        Writer out = new BufferedWriter(new OutputStreamWriter(new FileOutputStream(FileDescriptor.out),
            StandardCharsets.UTF_8));
        System.setOut(System.err);
        BufferedReader in = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
        new TckProtocol().serve(in, out);
        out.flush();
    }
}
