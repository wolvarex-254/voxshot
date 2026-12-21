import { Card, CardContent } from "@/components/ui/card";
import { AlertCircle } from "lucide-react";
import { Link } from "wouter";

export default function NotFound() {
  return (
    <div className="min-h-screen w-full flex items-center justify-center bg-background px-4">
      <Card className="w-full max-w-md bg-card border-border">
        <CardContent className="pt-6 space-y-4">
          <div className="flex items-center gap-3">
            <AlertCircle className="h-8 w-8 text-primary" />
            <h1 className="text-2xl font-mono font-bold text-foreground">404</h1>
          </div>
          <p className="text-base text-muted-foreground">That page does not exist on VoxShot.</p>
          <Link href="/" className="inline-block text-base font-mono text-primary hover:underline">
            Back to the playground →
          </Link>
        </CardContent>
      </Card>
    </div>
  );
}
