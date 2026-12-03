// Labels functions and globals in a Ghidra program from a CSV of address,kind,name lines
// (made by tools/re/gta_reversed_names.py). First prints whether a function already starts
// at a few known addresses (after auto-analysis: a check that the image is the 1.0 US exe).
// Best run before analysis, after SetupAnalysis.java, so the named functions take in the
// pieces they jump to:
//   -preScript SetupAnalysis.java -preScript ApplyNames.java <names.csv>
//@category SAEarth
import ghidra.app.cmd.function.CreateFunctionCmd;
import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.Address;
import ghidra.program.model.listing.Function;
import ghidra.program.model.symbol.Namespace;
import ghidra.program.model.symbol.SourceType;
import ghidra.program.model.symbol.SymbolTable;
import ghidra.app.util.NamespaceUtils;
import java.nio.file.Files;
import java.nio.file.Paths;
import java.util.ArrayList;
import java.util.List;

public class ApplyNames extends GhidraScript {
    private static final long[] CHECK = {0x430050L, 0x42F5A0L, 0x42F870L, 0x42DE80L, 0x434900L, 0x435830L, 0x436540L};

    private String[] split(String full) {
        int i = full.lastIndexOf("::");
        return i > 0 ? new String[] {full.substring(0, i), full.substring(i + 2)} : new String[] {"", full};
    }

    private Namespace namespace(String path) throws Exception {
        if (path.isEmpty()) return currentProgram.getGlobalNamespace();
        return NamespaceUtils.createNamespaceHierarchy(path, null, currentProgram, SourceType.IMPORTED);
    }

    @Override
    public void run() throws Exception {
        String[] args = getScriptArgs();
        for (long c : CHECK) {
            Function f = getFunctionAt(toAddr(c));
            Function g = getFunctionContaining(toAddr(c));
            println(String.format("check 0x%06X: function starts here=%s, containing=%s", c, f != null,
                    g == null ? "none" : g.getEntryPoint().toString()));
        }
        List<String> lines = Files.readAllLines(Paths.get(args[0]));
        SymbolTable st = currentProgram.getSymbolTable();
        int existing = 0, made = 0, inside = 0, failed = 0, data = 0, dupes = 0;
        List<String[]> funcs = new ArrayList<>();
        for (String line : lines) {
            String[] p = line.split(",", 3);
            if (p.length < 3 || p[2].trim().isEmpty()) continue;
            if (p[1].equals("func")) {
                funcs.add(p);
                Address a = toAddr(Long.decode(p[0]));
                if (getInstructionAt(a) == null && getFunctionContaining(a) == null) disassemble(a);
            } else {
                String[] n = split(p[2].trim());
                try {
                    st.createLabel(toAddr(Long.decode(p[0])), n[1], namespace(n[0]), SourceType.IMPORTED);
                    data++;
                } catch (Exception e) {
                    failed++;
                }
            }
        }
        // Create every named function first, then rebuild each body once all entries exist, so
        // no body runs on into a neighbour that was created after it.
        List<Function> named = new ArrayList<>();
        for (String[] p : funcs) {
            Address a = toAddr(Long.decode(p[0]));
            Function f = getFunctionAt(a);
            if (f == null) {
                Function c = getFunctionContaining(a);
                if (c != null) inside++;
                f = createFunction(a, null);
                if (f == null) {
                    failed++;
                    println("could not create " + p[2] + " at " + a);
                    continue;
                }
                made++;
            } else {
                existing++;
            }
            String[] n = split(p[2].trim());
            try {
                f.setParentNamespace(namespace(n[0]));
                f.setName(n[1], SourceType.IMPORTED);
            } catch (Exception e) {
                dupes++;
                f.setName(n[1] + "_" + a.toString(), SourceType.IMPORTED);
            }
            named.add(f);
        }
        for (Function f : named) {
            if (f.isThunk()) f.setThunkedFunction(null);
            CreateFunctionCmd.fixupFunctionBody(currentProgram, f, monitor);
        }
        println(String.format("names: %d functions already present, %d created (%d of them inside another function's body), %d failed, %d renamed with address for duplicates, %d globals",
                existing, made, inside, failed, dupes, data));
    }
}
