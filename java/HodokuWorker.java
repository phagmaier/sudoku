import generator.SudokuGenerator;
import generator.SudokuGeneratorFactory;
import java.lang.reflect.Field;
import java.util.EnumSet;
import java.util.Random;
import java.util.StringJoiner;
import solver.SudokuSolver;
import solver.SudokuSolverFactory;
import sudoku.Candidate;
import sudoku.ClipboardMode;
import sudoku.DifficultyType;
import sudoku.Options;
import sudoku.SolutionStep;
import sudoku.SolutionType;
import sudoku.StepConfig;
import sudoku.Sudoku2;

public final class HodokuWorker {
    private static final EnumSet<SolutionType> EXCLUDED = EnumSet.of(
            SolutionType.BRUTE_FORCE, SolutionType.TEMPLATE_SET, SolutionType.TEMPLATE_DEL);

    private static void loadProfile() {
        Options.resetAll();
        for (StepConfig step : Options.getInstance().solverSteps) {
            if (EXCLUDED.contains(step.getType())) {
                step.setEnabled(false);
            }
        }
    }

    public static void main(String[] args) {
        try {
            run(args);
            System.out.println("DONE");
        } catch (ReflectiveOperationException | RuntimeException failure) {
            failure.printStackTrace(System.err);
            System.exit(1);
        }
        System.exit(0);
    }

    private static void run(String[] args) throws ReflectiveOperationException {
        loadProfile();
        var techniques = new StringJoiner("\t", "T\t", "");
        for (SolutionType type : SolutionType.values()) {
            var config = type.getStepConfig();
            if (config != null && config.isEnabled()) {
                techniques.add(type.name());
            }
        }
        System.out.println(techniques);
        var solver = SudokuSolverFactory.getDefaultSolverInstance();
        switch (args[0]) {
            case "rate" -> {
                var grid = new Sudoku2();
                grid.setSudoku(args[1], false);
                rate(solver, grid, null);
            }
            case "generate" -> {
                var tier = DifficultyType.valueOf(args[1]);
                int remaining = Integer.parseInt(args[2]);
                int attempts = Integer.parseInt(args[3]);
                long seed = Long.parseLong(args[4]);
                var generator = SudokuGeneratorFactory.getDefaultGeneratorInstance();
                seedGenerator(generator, seed);
                for (int attempt = 0; remaining > 0 && attempt < attempts; attempt++) {
                    if (rate(solver, generator.generateSudoku(false), tier)) {
                        remaining--;
                    }
                }
            }
            default -> throw new IllegalArgumentException(args[0]);
        }
    }

    private static void seedGenerator(SudokuGenerator generator, long seed) throws ReflectiveOperationException {
        Field random = SudokuGenerator.class.getDeclaredField("rand");
        random.setAccessible(true);
        ((Random) random.get(generator)).setSeed(seed);
    }

    private static boolean rate(SudokuSolver solver, Sudoku2 givens, DifficultyType requested) {
        var solved = givens.clone();
        solver.setSudoku(solved);
        if (!solver.solve() || solver.getSteps().isEmpty()) {
            return false;
        }
        var tier = solver.getLevel().getType();
        if (requested != null && tier != requested) {
            return false;
        }
        System.out.printf("R\t%s\t%s\t%d\t%s%n", givens.getSudoku(ClipboardMode.CLUES_ONLY).replace('.', '0'),
                tier.name(), solver.getScore(), solved.getSudoku(ClipboardMode.VALUES_ONLY));
        for (SolutionStep step : solver.getSteps()) {
            printStep(solver, givens, step);
        }
        return true;
    }

    private static void printStep(SudokuSolver solver, Sudoku2 grid, SolutionStep step) {
        int[] before = grid.getValues().clone();
        var eliminations = new StringJoiner(",");
        for (Candidate candidate : step.getCandidatesToDelete().stream().distinct().toList()) {
            int cell = candidate.getIndex();
            int digit = candidate.getValue();
            if (grid.isCandidate(cell, digit)) {
                eliminations.add(cell + ":" + digit);
            }
        }
        solver.doStep(grid, step);
        var placements = new StringJoiner(",");
        for (int cell = 0; cell < before.length; cell++) {
            if (before[cell] != grid.getValue(cell)) {
                placements.add(cell + ":" + grid.getValue(cell));
            }
        }
        System.out.printf("S\t%s\t%s\t%s%n", step.getType().name(), placements, eliminations);
    }
}
