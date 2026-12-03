// Pre-analysis options for the 1.0 US exe. The exe has many functions split into pieces
// joined by plain jumps; the function-start searches turn those pieces into functions of
// their own and "Shared Return Calls" then reads the jumps as tail calls, so the named
// functions come out as stubs. With these off, functions start only at the entry point,
// at call targets and at the addresses ApplyNames labels before analysis, and a named
// function's body follows its jumps into its pieces.
// Usage (headless): -preScript SetupAnalysis.java  (before -preScript ApplyNames.java)
//@category SAEarth
import ghidra.app.script.GhidraScript;
import java.util.Map;

public class SetupAnalysis extends GhidraScript {
    private static final String[] OFF = {
        "Function Start Pre Search", "Function Start Search", "Function Start Search After Code",
        "Function Start Search After Data", "Shared Return Calls",
    };

    @Override
    public void run() throws Exception {
        Map<String, String> options = getCurrentAnalysisOptionsAndValues(currentProgram);
        for (String name : OFF) {
            if (!options.containsKey(name)) {
                println("no analysis option named " + name);
                continue;
            }
            setAnalysisOption(currentProgram, name, "false");
            println("analysis option " + name + ": " + options.get(name) + " -> false");
        }
    }
}
